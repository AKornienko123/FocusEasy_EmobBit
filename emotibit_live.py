"""Local, real-time EmotiBit OSC receiver (Python standard library only).

EmotiBit -> Oscilloscope -> OSC UDP 127.0.0.1:12345 -> this module.
Data are real: there is deliberately no artificial source in the application.
This is a research display, not validated physiology or emotion detection.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
import os
import socket
import struct
import threading
import time
from typing import Any

PORT = int(os.environ.get("FOCUSEASE_OSC_PORT", "12345"))
STAGES = ["Clearing a Space", "Felt Sense", "Handle", "Resonating", "Asking", "Receiving"]
METRICS = ("HR", "EA", "T1", "MOTION")
UNITS = {"HR": "bpm", "EA": "µS", "T1": "°C", "MOTION": "g (approx.)"}
CHANNELS = {
    "HR": "HR", "HEARTRATE": "HR", "HEART:RATE": "HR",
    "EA": "EA", "EDA": "EA", "GSR": "EA",
    "T1": "T1", "TEMP1": "T1", "TEMP:1": "T1", "TEMP": "T1",
    "TH": "TH", "THERM": "TH", "THERMOPILE": "TH",
    "AX": "AX", "ACC:X": "AX", "ACCX": "AX",
    "AY": "AY", "ACC:Y": "AY", "ACCY": "AY",
    "AZ": "AZ", "ACC:Z": "AZ", "ACCZ": "AZ",
}
# These are broad software sanity filters only, NOT clinical reference ranges.
LIMITS = {"HR": (30, 230), "EA": (0, 100), "T1": (15, 48), "TH": (15, 48),
          "AX": (-16, 16), "AY": (-16, 16), "AZ": (-16, 16)}


class OSCError(ValueError):
    pass


def _osc_string(data: bytes, offset: int) -> tuple[str, int]:
    if offset >= len(data):
        raise OSCError("Missing OSC string")
    terminator = data.find(b"\x00", offset)
    if terminator < 0:
        raise OSCError("Unterminated OSC string")
    try:
        value = data[offset:terminator].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise OSCError("Invalid OSC UTF-8") from exc
    padded = (terminator + 4) & ~3
    if padded > len(data):
        raise OSCError("Truncated OSC padding")
    return value, padded


def parse_osc_packet(data: bytes) -> list[tuple[str, list[Any]]]:
    """Read common OSC messages, including bundles and multiple numeric samples.

    Fail closed on unknown or malformed types (no third-party dependencies).
    """
    if not data or len(data) > 65535:
        raise OSCError("Invalid OSC packet size")
    if data.startswith(b"#bundle\x00"):
        if len(data) < 16:
            raise OSCError("Short OSC bundle")
        output: list[tuple[str, list[Any]]] = []
        off = 16  # '#bundle\\0' (8) + NTP timetag (8)
        while off < len(data):
            if off + 4 > len(data):
                raise OSCError("Truncated bundle element length")
            size = struct.unpack_from(">i", data, off)[0]
            off += 4
            if size < 4 or off + size > len(data):
                raise OSCError("Invalid OSC bundle element")
            output.extend(parse_osc_packet(data[off:off + size]))
            off += size
        return output
    address, off = _osc_string(data, 0)
    if not address.startswith("/"):
        raise OSCError("Invalid OSC address")
    types, off = _osc_string(data, off)
    if not types.startswith(","):
        raise OSCError("Missing OSC type tag")
    args: list[Any] = []
    for tag in types[1:]:
        if tag == "f":
            if off + 4 > len(data): raise OSCError("Truncated float")
            args.append(struct.unpack_from(">f", data, off)[0]); off += 4
        elif tag == "d":
            if off + 8 > len(data): raise OSCError("Truncated double")
            args.append(struct.unpack_from(">d", data, off)[0]); off += 8
        elif tag == "i":
            if off + 4 > len(data): raise OSCError("Truncated int")
            args.append(struct.unpack_from(">i", data, off)[0]); off += 4
        elif tag == "h":
            if off + 8 > len(data): raise OSCError("Truncated int64")
            args.append(struct.unpack_from(">q", data, off)[0]); off += 8
        elif tag == "s":
            item, off = _osc_string(data, off); args.append(item)
        elif tag == "T": args.append(True)
        elif tag == "F": args.append(False)
        elif tag == "N": args.append(None)
        elif tag == "b":
            if off + 4 > len(data): raise OSCError("Truncated blob length")
            length = struct.unpack_from(">i", data, off)[0]
            off += 4
            if length < 0 or off + length > len(data): raise OSCError("Invalid blob")
            args.append(None)  # no reason to retain binary payloads
            off += (length + 3) & ~3
        else:
            raise OSCError(f"Unsupported OSC type {tag!r}")
    return [(address, args)]


def _tag_for(address: str) -> str | None:
    # The recommended settings use /EmotiBit/0/HR etc. The final path segment
    # also accepts commonly used Oscilloscope names such as PPG:IR and ACC:X.
    if not address.startswith("/EmotiBit/"):
        return None
    leaf = address.rsplit("/", 1)[-1].upper()
    return CHANNELS.get(leaf)


def _valid(tag: str, value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return False
    if not math.isfinite(value):
        return False
    if tag in LIMITS:
        lo, hi = LIMITS[tag]
        return lo <= value <= hi
    return False



# Triangular membership functions. They describe
# chosen numeric ranges, NOT clinical categories, stress or emotional state.
TUTORIAL_FUZZY = {
    "HR": [("very low",30,42,58), ("low",42,58,74),
           ("normal",58,78,100), ("high",86,108,130),
           ("very high",112,138,170)],
    "T1": [("cool",33.8,34.8,35.5), ("slightly cool",34.8,35.4,35.9),
           ("comfortable",35.4,35.9,36.3),
           ("slightly warm",35.9,36.3,36.7), ("warm",36.3,36.8,37.4)],
}


def fuzzy_descriptors(tag: str, value: float | None) -> list[dict]:
    """Triangular degrees on illustrative ranges; not probabilities."""
    if value is None or tag not in TUTORIAL_FUZZY:
        return []
    degrees = []
    for term, a, b, c in TUTORIAL_FUZZY[tag]:
        if value <= a or value >= c: degree = 0.0
        elif value == b: degree = 1.0
        elif value < b: degree = (value - a) / (b - a)
        else: degree = (c - value) / (c - b)
        degrees.append({"term":term,"membership":round(degree,3)})
    return sorted((d for d in degrees if d["membership"]>0),
                  key=lambda d:d["membership"], reverse=True)

@dataclass
class Recording:
    start: float
    enabled: bool
    end: float | None = None
    # per second: {relative_second: {tag: [sum, count]}}
    buckets: dict[int, dict[str, list[float]]] = field(default_factory=dict)
    stage_markers: list[tuple[float, int]] = field(default_factory=list)
    discarded_seconds: int = 0
    # Offset of the latest sensor-capture epoch in the ORIGINAL session timeline.
    capture_start_offset: float = 0.0
    focus_start_offset: float | None = None
    preparation_duration_s: float = 0.0
    preparation_skipped: bool = False
    alerts: list[dict] = field(default_factory=list)
    alert_states: dict[str, str] = field(default_factory=dict)
    alert_candidates: dict[str, tuple[str, int]] = field(default_factory=dict)
    last_alert_second: dict[str, int] = field(default_factory=dict)
    alert_counter: int = 0
    question_markers: list[tuple[float, str, str, int]] = field(default_factory=list)

    def focus_begin(self, now: float, stage: int, question_id: str, question: str,
                    skipped: bool = False) -> None:
        if self.focus_start_offset is None:
            self.focus_start_offset = max(0.0, now - self.start)
            self.preparation_duration_s = self.focus_start_offset
            self.preparation_skipped = skipped
        self.stage(now, stage)
        self.question(now, question_id, question, stage)

    def question(self, now: float, step_id: str, text: str, stage: int) -> None:
        if not self.enabled or self.end is not None:
            return
        self.question_markers.append((now - self.start, step_id, text, stage))

    def append(self, timestamp: float, tag: str, value: float) -> None:
        if not self.enabled or self.end is not None:
            return
        sec = max(0, int(timestamp - self.start))
        if sec > 7200:  # two-hour research session upper bound
            self.discarded_seconds += 1
            return
        entry = self.buckets.setdefault(sec, {})
        item = entry.setdefault(tag, [0.0, 0.0])
        item[0] += value
        item[1] += 1

    def stage(self, timestamp: float, number: int) -> None:
        if self.end is not None or not self.enabled:
            return
        if not self.stage_markers or self.stage_markers[-1][1] != number:
            self.stage_markers.append((timestamp - self.start, number))

    def averages(self) -> list[dict]:
        out = []
        for sec, entries in sorted(self.buckets.items()):
            row = {"second": sec}
            for tag, (total, count) in entries.items():
                if tag in METRICS or tag == "TH":
                    if not count:
                        continue
                    row[tag] = round(total / count, 5)
            out.append(row)
        return out


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def _window_mean(rows: list[dict], tag: str, a: int, b: int, minimum: int = 5) -> float | None:
    values = [float(row[tag]) for row in rows if a <= row["second"] < b and tag in row]
    return _mean(values) if len(values) >= minimum else None


def summarize(recording: Recording) -> dict:
    """Baseline vs last 30 s of Focusing; include only interpretable comparisons."""
    from biofeedback import baseline_window, baseline_snapshot
    rows = recording.averages()
    length = max(0, int((recording.end or time.time()) - recording.start))
    focus = int(recording.focus_start_offset or 0)
    baseline = baseline_snapshot(recording, rows)
    start_a, start_b, source = baseline_window(recording)
    final_a, final_b = max(focus, length - 30), length
    sufficient = length - max(focus, int(recording.capture_start_offset)) >= 65 and final_a >= start_b
    result: dict[str, Any] = {
        'duration_s': length,
        'focusing_duration_s': max(0, length - focus),
        'preparation_seconds': round(recording.preparation_duration_s, 1),
        'preparation_skipped': recording.preparation_skipped,
        'sampled_seconds': len(rows),
        'baseline': {'source': source, 'start_second': start_a, 'end_second': start_b},
        'final_seconds': [final_a, final_b],
        'metrics': {}, 'stages': [], 'observations': list(recording.alerts),
        'notes': ['Sensor changes can have many causes; this is not emotion detection.'],
    }
    for tag in METRICS:
        channel = tag
        if tag == 'T1':
            def usable(ch):
                return (int(_window_mean(rows,ch,start_a,start_b,8) is not None and
                            _window_mean(rows,ch,final_a,final_b,8) is not None),
                        sum(ch in r for r in rows))
            channel = max(('T1','TH'), key=usable)
        a = _window_mean(rows,channel,start_a,start_b,minimum=8) if sufficient else None
        b = _window_mean(rows,channel,final_a,final_b,minimum=8) if sufficient else None
        count = sum(channel in row for row in rows)
        issue = None
        if count == 0 and tag == 'T1':
            issue = 'No temperature signal (T1 or TH) was received through OSC.'
        elif count == 0:
            issue = 'No usable signal was received.'
        elif not sufficient:
            issue = 'Not enough time for separate baseline and final windows.'
        elif a is None or b is None:
            issue = 'Not enough readings in both comparison windows.'
        result['metrics'][tag] = {
            'source': channel,
            'baseline': a, 'end': b,
            'delta': round(b-a,3) if a is not None and b is not None else None,
            'unit': UNITS[tag],
            'observed_seconds': count,
            'issue': issue,
            'fuzzy_start': fuzzy_descriptors(tag,a)[:2],
            'fuzzy_end': fuzzy_descriptors(tag,b)[:2],
        }
    for i,(begin,stage) in enumerate(recording.stage_markers):
        end_s = recording.stage_markers[i+1][0] if i+1<len(recording.stage_markers) else length
        a,b=max(0,int(begin)),max(0,int(end_s))
        if b<=a or not 0<=stage<len(STAGES):
            continue
        item={'name': STAGES[stage], 'stage_index':stage+1,
              'start_second':a,'end_second':b, 'duration_s':b-a}
        for tag in ('HR','EA','MOTION'):
            item[tag]=_window_mean(rows,tag,a,b,minimum=3)
        result['stages'].append(item)
    result['per_second']=rows
    return result


class EmotiBitReceiver:
    """OSC listener and per-session in-memory data. No network transmission out."""

    def __init__(self, host: str = "127.0.0.1", port: int = PORT) -> None:
        self.host, self.port = host, port
        self.lock = threading.RLock()
        self.sock: socket.socket | None = None
        self.thread: threading.Thread | None = None
        self.error: str | None = None
        self.last_received: float | None = None
        self.latest: dict[str, tuple[float, float]] = {}
        self.recent: dict[str, deque[tuple[float, float]]] = {tag: deque(maxlen=5000) for tag in METRICS}
        self.sessions: dict[str, Recording] = {}
        self.axes: dict[str, tuple[float, float]] = {}
        self.total_packets = 0
        self.recognized_packets = 0
        self.temperature_seen = {"T1": 0, "TH": 0}
        self.temperature_rejected = {"T1": 0, "TH": 0}
        self.device_index: str | None = None

    def start(self) -> None:
        if self.sock:
            return
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind((self.host, self.port))
            sock.settimeout(0.5)
            self.sock = sock
        except OSError as exc:
            self.error = f"OSC listener could not bind {self.host}:{self.port}: {exc}"
            return
        self.thread = threading.Thread(target=self._listen, name="FocusEase OSC receiver", daemon=True)
        self.thread.start()

    def close(self) -> None:
        if self.sock:
            self.sock.close()
            self.sock = None
        if self.thread:
            self.thread.join(timeout=1)

    def _listen(self) -> None:
        while self.sock:
            try:
                packet, sender = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            if sender[0] not in ("127.0.0.1", "::1"):
                continue
            try:
                messages = parse_osc_packet(packet)
            except (OSCError, struct.error):
                continue
            now = time.time()
            with self.lock:
                self.total_packets += 1
                for address, args in messages:
                    tag = _tag_for(address)
                    if not tag:
                        continue
                    if tag in self.temperature_seen:
                        self.temperature_seen[tag] += 1
                    accepted = [float(v) for v in args if _valid(tag, v)]
                    if tag in self.temperature_rejected and not accepted:
                        self.temperature_rejected[tag] += 1
                    if not accepted:
                        continue
                    self.recognized_packets += 1
                    # Prefix index 0 is an OSC routing index, NOT the device's hardware ID.
                    path_parts = address.split("/")
                    if len(path_parts) >= 4:
                        self.device_index = path_parts[2]
                    for v in accepted:
                        self._add(tag, v, now)

    def _add(self, tag: str, val: float, now: float) -> None:
        self.last_received = now
        self.latest[tag] = (now, val)
        if tag in self.recent:
            self.recent[tag].append((now, val))
        for record in self.sessions.values():
            record.append(now, tag, val)
        if tag in ("AX", "AY", "AZ"):
            self.axes[tag] = (now, val)
            if tag == "AZ" and all(axis in self.axes and now - self.axes[axis][0] < .6
                                   for axis in ("AX", "AY", "AZ")):
                x, y, z = (self.axes[axis][1] for axis in ("AX", "AY", "AZ"))
                motion = abs(math.sqrt(x * x + y * y + z * z) - 1.0)
                if math.isfinite(motion):
                    self.latest["MOTION"] = (now, motion)
                    self.recent["MOTION"].append((now, motion))
                    for record in self.sessions.values():
                        record.append(now, "MOTION", motion)

    def begin(self, sid: str, enabled: bool, stage: int = 0, preparing: bool = False,
              question_id: str = '', question: str = '') -> None:
        with self.lock:
            rec = Recording(time.time(), enabled)
            self.sessions[sid] = rec
            if enabled and not preparing:
                rec.focus_begin(time.time(), stage, question_id, question, skipped=True)

    def configure(self, sid: str, enabled: bool, stage: int) -> None:
        with self.lock:
            rec = self.sessions[sid]
            if rec.end is not None:
                return
            if enabled and not rec.enabled:
                # Restart sensor capture while retaining the original session clock.
                now = time.time()
                rec.capture_start_offset = now - rec.start
                rec.buckets.clear()
                rec.stage_markers.clear()
                rec.question_markers.clear()
                rec.alerts.clear()
                rec.alert_states.clear()
                rec.alert_candidates.clear()
                rec.last_alert_second.clear()
                self.axes.clear()
                rec.enabled = True
                rec.stage(now, stage)
            elif not enabled and rec.enabled:
                rec.enabled = False
                rec.buckets.clear()
                rec.stage_markers.clear()
                rec.question_markers.clear()
                rec.alerts.clear()
                rec.alert_states.clear()
                rec.alert_candidates.clear()
                rec.last_alert_second.clear()

    def complete_preparation(self, sid: str, stage: int, question_id: str,
                             question: str, skipped: bool) -> dict:
        with self.lock:
            rec = self.sessions[sid]
            if rec.focus_start_offset is None:
                rec.focus_begin(time.time(), stage, question_id, question, skipped)
            return {'duration_seconds': round(rec.preparation_duration_s, 1),
                    'skipped': rec.preparation_skipped}

    def question(self, sid: str, step_id: str, question: str, stage: int) -> None:
        with self.lock:
            rec = self.sessions.get(sid)
            if rec and rec.enabled and rec.focus_start_offset is not None:
                rec.question(time.time(), step_id, question, stage)

    def detect_observations(self, sid: str, stage: str, question: str,
                            question_id: str) -> list[dict]:
        from biofeedback import observe
        with self.lock:
            rec = self.sessions.get(sid)
            return observe(rec, time.time(), stage, question, question_id) if rec else []

    def stage(self, sid: str, stage: int) -> None:
        with self.lock:
            rec = self.sessions.get(sid)
            if rec:
                rec.stage(time.time(), stage)

    def finish(self, sid: str) -> None:
        with self.lock:
            rec = self.sessions.get(sid)
            if rec and rec.end is None:
                rec.end = time.time()

    def status(self, sid: str | None = None, with_series: bool = True) -> dict:
        with self.lock:
            now = time.time()
            rec = self.sessions.get(sid) if sid else None
            enabled = rec.enabled if rec else False
            capture_start = rec.start + rec.capture_start_offset if rec else 0.0
            recent_any = (self.last_received is not None
                          and now - self.last_received <= 4.0
                          and self.last_received >= capture_start)
            fields: dict[str, Any] = {}
            for tag in METRICS:
                item = self.latest.get(tag)
                age = now - item[0] if item else None
                fields[tag] = {
                    "value": round(item[1], 3) if recent_any and age is not None
                             and age <= 4 and item[0] >= capture_start else None,
                    "age_s": round(age, 1) if age is not None else None,
                    "unit": UNITS[tag],
                }
            # T1 is a stable public metric alias; the source is explicit.
            if fields["T1"]["value"] is None:
                therm = self.latest.get("TH")
                if recent_any and therm and now - therm[0] <= 4 and therm[0] >= capture_start:
                    fields["T1"] = {"value": round(therm[1], 3),
                                     "age_s": round(now - therm[0], 1),
                                     "unit": "°C", "source": "TH"}
                else:
                    fields["T1"]["source"] = None
            else:
                fields["T1"]["source"] = "T1"
            if not enabled:
                for item in fields.values():
                    item['value'] = None
            series: dict[str, list[dict]] = {}
            if with_series and enabled:
                for tag in ("HR", "EA"):
                    # One mean per wall-clock second for a small frontend chart.
                    groups: dict[int, list[float]] = {}
                    for ts, value in self.recent[tag]:
                        if now - ts > 60: continue
                        index = int(ts)
                        b = groups.setdefault(index, [0.0, 0.0])
                        b[0] += value
                        b[1] += 1
                    series[tag] = [{"second": t, "value": round(s / n, 4)}
                                   for t, (s, n) in sorted(groups.items()) if n]
            if self.error:
                status = "error"
            elif not enabled:
                status = "off"
            elif recent_any:
                available = sum(fields[k]["value"] is not None for k in METRICS)
                status = "live" if available == len(METRICS) else "partial" if available else "waiting"
            else:
                status = "waiting"
            baseline_status = None
            if rec and enabled and rec.focus_start_offset is not None:
                from biofeedback import baseline_snapshot
                baseline = baseline_snapshot(rec, rec.averages())
                channels = ('HR', 'EA', 'T1', 'MOTION')
                available_channels = [tag for tag in channels if baseline[tag] is not None]
                baseline_status = {'source': baseline['source'], 'ready': bool(available_channels),
                                   'available_channels': available_channels}
            result = {
                "enabled": enabled,
                "status": status,
                "listener": f"{self.host}:{self.port}",
                "error": self.error,
                "last_packet_age_s": round(now - self.last_received, 1) if self.last_received else None,
                "received_packets": self.total_packets,
                "recognized_messages": self.recognized_packets,
                "metrics": fields,
                "temperature_diagnostics": {
                    "T1_messages": self.temperature_seen["T1"],
                    "TH_messages": self.temperature_seen["TH"],
                    "T1_rejected": self.temperature_rejected["T1"],
                    "TH_rejected": self.temperature_rejected["TH"],
                },
                "series": series,
                "session_finished": bool(rec and rec.end is not None),
                "preparing": bool(rec and enabled and rec.focus_start_offset is None),
                "observations": list(rec.alerts[-20:]) if rec and enabled else [],
                "observation_total": rec.alert_counter if rec and enabled else 0,
                "baseline_status": baseline_status,
                "summary": summarize(rec) if rec and rec.enabled and rec.end is not None else None,
                "missing_channels": [tag for tag in ("HR", "EA", "T1", "MOTION") if fields[tag]["value"] is None]
            }
            return result
