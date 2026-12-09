"""Deterministic successor schedules; the current round survives installation."""
import copy
import json
from pathlib import Path

DAY = 86400
with open(Path(__file__).with_name('event_rotation_config.json'), encoding='utf-8') as handle:
    CONFIG = json.load(handle)


def validate(config):
    assert type(config['version']) is int and config['version'] > 0
    assert type(config['reset_hour_china']) is int and 0 <= config['reset_hour_china'] < 24
    assert type(config['history_limit']) is int and config['history_limit'] > 0
    for kind in ('integral', 'championship'):
        for key, policy in config[kind].items():
            assert str(int(key)) == key
            assert type(policy['interval_days']) is int and policy['interval_days'] > 0
            assert type(policy['offset_days']) is int and policy['offset_days'] >= 0


validate(CONFIG)


def legacy_window(first_begin, registration, duration, rewards, now):
    length = registration + duration + rewards
    period = max(0, (now - first_begin) // length)
    begin = first_begin + period * length
    return {'period': period, 'begin': begin, 'start': begin + registration,
            'end': begin + registration + duration, 'finish': begin + length}


def phase(window, now):
    if now < window['start']:
        return 'upcoming'
    if now < window['end']:
        return 'active'
    if now < window['finish']:
        return 'rewards'
    return 'closed'


def _window(entry, now):
    current = entry['current']
    if now < current['finish']:
        result = dict(current)
    else:
        first = entry['first_begin']
        interval = entry['interval']
        index = max(0, (now - first) // interval)
        begin = first + index * interval
        if now >= begin + entry['length']:
            index += 1
            begin += interval
        result = {
            'period': current['period'] + 1 + index,
            'begin': begin,
            'start': begin + entry['registration'],
            'end': begin + entry['registration'] + entry['duration'],
            'finish': begin + entry['length'],
        }
    # Clock corrections must not erase a newer round or reopen an archived claim set.
    last = entry.get('last_window')
    return dict(last) if last and last['period'] > result['period'] else result


def resolve(store, kind, key, now, legacy):
    """Return (window, metadata_changed), including the next round during gaps."""
    policy = CONFIG[kind][str(key)]
    rotation = store.setdefault('rotation', {})
    entries = rotation.setdefault(kind, {})
    entry = entries.get(str(key))
    changed = not entry or entry['version'] != CONFIG['version']
    if changed:
        registration = (legacy['start'] - legacy['begin'])
        duration = (legacy['end'] - legacy['start'])
        rewards = (legacy['finish'] - legacy['end'])
        length = registration + duration + rewards
        interval = policy['interval_days'] * DAY
        if interval < length:
            raise ValueError('Rotation interval is shorter than event phases: %s/%s' % (kind, key))
        shift = (8 - CONFIG['reset_hour_china']) * 3600
        # A versioned policy edit waits until the already-advertised round ends.
        current = _window(entry, now) if entry else dict(legacy)
        boundary = (current['finish'] + shift + DAY - 1) // DAY * DAY - shift
        first_begin = boundary + policy['offset_days'] * DAY
        entry = {
            'version': CONFIG['version'], 'current': current,
            'first_begin': first_begin,
            'interval': interval, 'length': length,
            'registration': registration,
            'duration': duration,
            'rewards': rewards,
        }
        entries[str(key)] = entry
    window = _window(entry, now)
    if entry.get('last_window') != window:
        entry['last_window'] = dict(window)
        changed = True
    return window, changed


def preview(entry, now, until):
    """Enumerate advertised rounds without changing live time or progression."""
    rows = []
    cursor = now
    while cursor < until:
        window = _window(entry, cursor)
        if window['begin'] >= until:
            break
        rows.append(window)
        cursor = window['finish']
    return rows


def advance(store, kind, key, row, window, now):
    """Archive one actual stored round, never fabricate scores for missed rounds."""
    changed = False
    if row.get('period') != window['period']:
        if 'period' in row:
            history = store.setdefault('event_history', {}).setdefault(kind, {}).setdefault(str(key), [])
            snapshot = copy.deepcopy(row)
            snapshot['closed_at'] = now
            history.append(snapshot)
            del history[:-CONFIG['history_limit']]
        row.clear()
        row.update(period=window['period'], score=0, claimed=[])
        if kind == 'championship':
            row['rank_claimed'] = 0
        changed = True
    if row.get('window') != window:
        row['window'] = dict(window)
        changed = True
    return changed
