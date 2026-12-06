"""Relative-to-baseline physiological observations for FocusEase.

No emotion recognition: the rules compare numeric changes only. Observations
are attached to a time and question; they cannot prove what caused a change.
"""
from __future__ import annotations
from datetime import datetime, timezone
from statistics import mean
from typing import Any

from fuzzy import sensor_reflection


def mean_window(rows: list[dict], tag: str, start: int, end: int, n: int = 8) -> float | None:
    values = [float(row[tag]) for row in rows if start <= row['second'] < end and tag in row]
    return round(mean(values), 4) if len(values) >= n else None


def baseline_window(record) -> tuple[int, int, str]:
    focus = int(record.focus_start_offset or 0)
    capture = int(record.capture_start_offset)
    if capture <= focus and record.preparation_duration_s >= 30:
        return max(0, focus - 30), focus, 'preparation'
    start = max(focus, capture)
    return start, start + 30, 'after-reconnection' if capture > focus + 1 else 'early-session'


def baseline_snapshot(record, rows: list[dict]) -> dict:
    a, b, origin = baseline_window(record)
    return {'source': origin, 'start_second': a, 'end_second': b,
            'HR': mean_window(rows, 'HR', a, b),
            'EA': mean_window(rows, 'EA', a, b),
            'MOTION': mean_window(rows, 'MOTION', a, b, n=4)}


def observe(record, now: float, stage: str, question: str, question_id: str) -> list[dict]:
    """Check 12-s averages. Two consecutive checks are needed for a transition."""
    if not record.enabled or record.end is not None or record.focus_start_offset is None:
        return []
    rows = record.averages()
    second = int(now - record.start)
    a, b, _ = baseline_window(record)
    if second < b + 12:
        return []
    baseline = baseline_snapshot(record, rows)
    motion = mean_window(rows, 'MOTION', second - 12, second, n=4)
    if motion is None:
        # No accelerometer samples: cannot infer that the participant is still.
        record.alert_candidates.clear()
        return []
    notices = []
    for tag, unit in (('HR', 'bpm'), ('EA', 'µS')):
        base = baseline[tag]
        current = mean_window(rows, tag, second - 12, second, n=8)
        if current is None or base is None:
            continue
        threshold = 9.0 if tag == 'HR' else max(.12, abs(base) * .18)
        change = round(current - base, 4)
        direction = 'higher' if change >= threshold else 'lower' if change <= -threshold else 'near'
        previous = record.alert_states.get(tag, 'near')
        # The hysteresis band avoids rapid on/off oscillation.
        if previous != 'near' and abs(change) <= threshold * .45:
            direction = 'near'
        elif previous != 'near' and direction == 'near':
            direction = previous
        # Movement is not a psychological state; it only suppresses uncertain changes.
        if motion is not None and motion > .18 and direction != 'near':
            record.alert_candidates.pop(tag, None)
            continue
        if direction == previous:
            record.alert_candidates.pop(tag, None)
            continue
        old_dir, count = record.alert_candidates.get(tag, ('', 0))
        count = count + 1 if direction == old_dir else 1
        record.alert_candidates[tag] = (direction, count)
        if count < 2 or (second - record.last_alert_second.get(tag, -999)) < 30:
            continue
        rule = sensor_reflection(abs(change) / threshold, motion)
        if direction != 'near' and not rule['offer_reflection']:
            continue
        record.alert_states[tag] = direction
        record.alert_candidates.pop(tag, None)
        record.last_alert_second[tag] = second
        label = 'Heart rate' if tag == 'HR' else 'Skin conductance'
        if direction == 'near':
            title = f'{label} moved closer to the starting level'
            body = 'The recent signal is closer to the starting level. No particular cause can be inferred.'
        else:
            title = f'{label} is {direction} than your starting level'
            body = 'Did you notice anything around this moment? There may be several explanations.'
        record.alert_counter += 1
        event = {'event_id': record.alert_counter,
                 'timestamp_utc': datetime.fromtimestamp(now, timezone.utc).isoformat(timespec='milliseconds'),
                 'second': second,
                 'focusing_stage': stage,
                 'question_id': question_id,
                 'question': question,
                 'metric': tag, 'direction': direction,
                 'baseline_value': round(base, 3), 'recent_value': round(current, 3),
                 'difference': round(change, 3), 'unit': unit, 'window_seconds': 12,
                 'baseline_source': baseline['source'],
                 'title': title, 'message': body,
                 'fuzzy_reflection': rule}
        record.alerts.append(event)
        notices.append(event)
    return notices
