"""FocusEase v1.0.2: local-only Guided Mentor with optional EmotiBit and research logs.

Launch with start_windows.bat on Windows or `python server.py` elsewhere.
No external Python dependencies. All HTTP/OSC interfaces bind to loopback.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, Thread
from urllib.parse import urlsplit, parse_qs
import json
import os

from engine import start_session
from emotibit_live import EmotiBitReceiver
from session_store import SessionStore

ROOT = Path(__file__).resolve().parent
SESSIONS: dict = {}
LOCK = Lock()
RECEIVER = EmotiBitReceiver()
STORE = SessionStore()
STOP_PERSIST = Event()


def persist_loop() -> None:
    """Persist completed 1-second sensor aggregates even when no chat answers arrive."""
    while not STOP_PERSIST.wait(2.0):
        with RECEIVER.lock:
            for sid, recording in list(RECEIVER.sessions.items()):
                try:
                    STORE.persist_sensor(sid, recording)
                except (OSError, ValueError) as exc:
                    print('Sensor log warning:', exc)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Avoid logging potentially sensitive URL parameters or chat content.
        return

    def respond(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def send_archive(self, data: bytes, sid: str) -> None:
        self.send_response(200)
        self.send_header('Content-Type', 'application/zip')
        self.send_header('Content-Disposition', f'attachment; filename="FocusEase_session_{sid[:10]}.zip"')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parts = urlsplit(self.path)
        path = parts.path
        if path in ('/', '/index.html'):
            body = (ROOT / 'index.html').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)
            return
        if path == '/api/health':
            return self.respond(200, {'status': 'ok', 'version': '1.0.2', 'osc_listener_error': RECEIVER.error})
        if path in ('/api/sensor/status', '/api/session/export', '/api/session/report'):
            params = parse_qs(parts.query)
            sid = params.get('session_id', [''])[0]
            with LOCK:
                if sid not in SESSIONS:
                    return self.respond(404, {'error': 'Session not found'})
                if path == '/api/sensor/status':
                    return self.respond(200, RECEIVER.status(sid))
                if path == '/api/session/report':
                    stored = STORE.sessions[sid]
                    report = stored.report or STORE.build_report(stored, SESSIONS[sid].current(), RECEIVER.status(sid, False))
                    return self.respond(200, {'report': report, 'logging_enabled': stored.save,
                                              'log_directory': STORE.location(sid)})
                archive = STORE.archive(sid)
                if archive is None:
                    return self.respond(409, {'error': 'Local saving was disabled for this session'})
                return self.send_archive(archive, sid)
        return self.respond(404, {'error': 'Not found'})

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in ('/api/start', '/api/reply', '/api/finish', '/api/sensor/configure'):
            return self.respond(404, {'error': 'Unknown endpoint'})
        try:
            size = int(self.headers.get('Content-Length', 0))
            if size < 0 or size > 20000:
                return self.respond(413, {'error': 'Request too large'})
            data = json.loads(self.rfile.read(size) or b'{}')
            if not isinstance(data, dict):
                return self.respond(400, {'error': 'Expected a JSON object'})
        except (ValueError, json.JSONDecodeError):
            return self.respond(400, {'error': 'Invalid JSON'})
        with LOCK:
            if path == '/api/start':
                if not isinstance(data.get('save_session', False), bool):
                    return self.respond(400, {'error': 'save_session must be boolean'})
                s = start_session()
                SESSIONS[s.id] = s
                sensor_enabled = data.get('sensor_enabled') is True
                RECEIVER.begin(s.id, sensor_enabled, stage=0)
                state = s.current()
                stored = STORE.begin(s.id, save=data.get('save_session') is True,
                                     sensor_enabled=sensor_enabled, state=state)
                return self.respond(200, {**state, 'logging_enabled': stored.save})
            sid = str(data.get('session_id', ''))
            s = SESSIONS.get(sid)
            if not s:
                return self.respond(404, {'error': 'Session not found. Start a new one.'})
            if path == '/api/sensor/configure':
                if not isinstance(data.get('enabled'), bool):
                    return self.respond(400, {'error': 'enabled must be a boolean'})
                if s.completed:
                    return self.respond(409, {'error': 'Session is finished'})
                current_stage = s.current()['progress']['stage']
                RECEIVER.configure(sid, data['enabled'], current_stage)
                STORE.sensor_change(sid, enabled=data['enabled'])
                return self.respond(200, RECEIVER.status(sid))
            if path == '/api/finish':
                result = s.finish()
                RECEIVER.finish(sid)
                report = STORE.finish(sid, result, RECEIVER.status(sid, False), RECEIVER.sessions.get(sid))
                return self.respond(200, {**result, 'research_report': report,
                                          'logging_enabled': STORE.sessions[sid].save})
            answer = data.get('answer', '')
            if not isinstance(answer, (str, int, float)) or len(str(answer)) > 500:
                return self.respond(400, {'error': 'Answer must be short text or a number'})
            before = s.current()
            result = s.reply(answer, skip=data.get('skip') is True)
            if result.get('error'):
                return self.respond(200, result)
            STORE.answer(sid, before=before, after=result,
                         raw_answer=str(answer), skipped=data.get('skip') is True)
            if s.completed:
                RECEIVER.finish(sid)
                report = STORE.finish(sid, result, RECEIVER.status(sid, False), RECEIVER.sessions.get(sid))
                result = {**result, 'research_report': report}
            else:
                RECEIVER.stage(sid, result['progress']['stage'])
            return self.respond(200, {**result, 'logging_enabled': STORE.sessions[sid].save})


if __name__ == '__main__':
    port = int(os.environ.get('FOCUSEASE_PORT', '8765'))
    app = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    RECEIVER.start()
    thread = Thread(target=persist_loop, name='FocusEase sensor log writer', daemon=True)
    thread.start()
    print(f'FocusEase v1.0.2 — open http://127.0.0.1:{port}')
    print(f'EmotiBit OSC listener: 127.0.0.1:{RECEIVER.port}')
    if RECEIVER.error:
        print('Sensor listener warning:', RECEIVER.error)
    print('Local session logs (if enabled):', STORE.root)
    print('Press Ctrl+C to stop FocusEase.')
    try:
        app.serve_forever()
    except KeyboardInterrupt:
        print('\nFocusEase stopped.')
    finally:
        STOP_PERSIST.set()
        thread.join(timeout=3)
        with RECEIVER.lock:
            for sid, recording in list(RECEIVER.sessions.items()):
                try:
                    STORE.persist_sensor(sid, recording, finish=True)
                except OSError:
                    pass
        app.server_close()
        RECEIVER.close()
