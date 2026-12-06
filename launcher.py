"""Windows one-click launcher: FocusEase server + browser + EmotiBit Oscilloscope.

The Oscilloscope OSC checkbox and EmotiBit device selection remain manual in the
stock app. No UI automation, fake sensor data, or elevation to admin rights.
"""
from __future__ import annotations

import csv
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / 'local_config.json'
PORT = int(os.environ.get('FOCUSEASE_PORT', '8765'))
URL = f'http://127.0.0.1:{PORT}'


def running_oscilloscope() -> bool:
    if os.name != 'nt':
        return False
    try:
        result = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True,
                                text=True, timeout=6, check=True)
        names = [r[0].lower() for r in csv.reader(StringIO(result.stdout)) if r]
        return any('emotibit' in n and 'oscilloscope' in n for n in names)
    except (OSError, subprocess.SubprocessError):
        return False


def candidate_paths() -> list[Path]:
    paths: list[Path] = []
    try:
        config = json.loads(CONFIG_FILE.read_text(encoding='utf-8'))
        if config.get('oscilloscope_path'):
            paths.append(Path(config['oscilloscope_path']))
    except (OSError, ValueError, TypeError):
        pass
    for env in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
        home = os.environ.get(env)
        if not home:
            continue
        base = Path(home)
        for prefix in ('EmotiBit/EmotiBit Oscilloscope',
                       'EmotiBit', 'Programs/EmotiBit/EmotiBit Oscilloscope',
                       'Programs/EmotiBit'):
            directory = base / prefix
            for name in ('EmotiBit Oscilloscope.exe', 'EmotiBitOscilloscope.exe',
                         'EmotiBit Oscilloscope.lnk', 'EmotiBitOscilloscope.lnk',
                         'bin/EmotiBit Oscilloscope.exe', 'bin/EmotiBitOscilloscope.exe'):
                paths.append(directory / name)
            if directory.is_dir():
                # Some release packages use different capitalization/file names.
                try:
                    paths.extend(p for p in directory.glob('*.exe')
                                 if 'oscilloscope' in p.name.lower())
                    paths.extend(p for p in (directory / 'bin').glob('*.exe')
                                 if 'oscilloscope' in p.name.lower())
                except OSError:
                    pass
    for env, suffix in (('APPDATA', 'Microsoft/Windows/Start Menu/Programs'),
                        ('PROGRAMDATA', 'Microsoft/Windows/Start Menu/Programs')):
        home = os.environ.get(env)
        if home:
            menu = Path(home) / suffix
            if menu.is_dir():
                paths.extend(p for p in menu.rglob('*.lnk')
                             if 'oscilloscope' in p.stem.lower() and 'emotibit' in str(p).lower())
    return paths


def select_once() -> Path | None:
    if os.name != 'nt':
        return None
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        filename = filedialog.askopenfilename(
            title='Select EmotiBit Oscilloscope (once)',
            filetypes=[('Applications and shortcuts', '*.exe *.lnk'), ('All files', '*.*')])
        root.destroy()
        if filename and Path(filename).is_file():
            CONFIG_FILE.write_text(json.dumps({'oscilloscope_path': filename}, indent=2), encoding='utf-8')
            return Path(filename)
    except Exception as exc:
        print('File picker unavailable:', exc)
    return None


def launch_oscilloscope() -> None:
    if os.name != 'nt':
        print('Auto launch of Oscilloscope is for Windows; launch it manually here.')
        return
    if running_oscilloscope():
        print('[EmotiBit] Oscilloscope is already running; not starting another instance.')
        return
    choices = [p for p in candidate_paths() if p.is_file()]
    target = choices[0] if choices else None
    if not target:
        print('[EmotiBit] Installation not found automatically.')
        print('Select the Oscilloscope EXE or Start Menu shortcut once (Cancel = skip).')
        target = select_once()
    if not target:
        print('[EmotiBit] Skipped auto launch. The chatbot works without a sensor.')
        return
    try:
        os.startfile(str(target))  # Windows Shell also supports .lnk shortcuts.
        print('[EmotiBit] Launched:', target)
    except OSError as exc:
        print('[EmotiBit] Could not start Oscilloscope:', exc)
    print('[EmotiBit] After choosing the device, enable Output List > OSC manually.')
    print('[EmotiBit] OSC destination must be 127.0.0.1:12345 (configure once).')


def server_version() -> str | None:
    try:
        with urllib.request.urlopen(URL + '/api/health', timeout=0.9) as response:
            return str(json.load(response).get('version', '?'))
    except Exception:
        return None


def port_open() -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        return sock.connect_ex(('127.0.0.1', PORT)) == 0


def main() -> int:
    print('FocusEase v1.1.1 — one-click local research mode')
    print('Site:', URL)
    if port_open():
        version = server_version()
        if version != '1.1.1':
            print(f'ERROR: port {PORT} is occupied by another server (version: {version}).')
            print('Stop the previous FocusEase version before opening this one.')
            return 1
        print('FocusEase v1.1.1 server already running. Reopening browser.')
        launch_oscilloscope()
        webbrowser.open(URL)
        return 0

    server = subprocess.Popen([sys.executable, '-u', str(ROOT / 'server.py')], cwd=str(ROOT))
    try:
        for _ in range(70):
            if server.poll() is not None:
                print('Server exited unexpectedly. Return code:', server.returncode)
                return 1
            if server_version() == '1.1.1':
                break
            time.sleep(0.1)
        else:
            print('Server was not ready. Check whether port', PORT, 'is available.')
            return 1
        launch_oscilloscope()
        webbrowser.open(URL)
        print('\nAll components launched. Keep this window open during the session.')
        print('To stop FocusEase: Ctrl+C. Oscilloscope remains open independently.')
        server.wait()
        return server.returncode or 0
    except KeyboardInterrupt:
        print('\nStopping FocusEase server...')
        return 0
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == '__main__':
    sys.exit(main())
