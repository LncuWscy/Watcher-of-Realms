"""Reversible summon-page inspection session; never rewrites event schedules."""
import json
import os
from pathlib import Path

PATH = Path(os.environ.get('WOR_GACHA_PREVIEW_PATH') or
            Path(__file__).with_name('gacha_preview.json'))
_stamp = None
_config = {}
_ids = frozenset()


def config():
    global _stamp, _config, _ids
    try:
        stat = PATH.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        stamp = None
    if stamp == _stamp:
        return _config
    result, ids = {}, frozenset()
    if stamp is not None:
        try:
            data = json.loads(PATH.read_text(encoding='utf-8-sig'))
            values = data['pool_ids']
            if (data.get('mode') == 'screenshot_preview' and data.get('enabled') is True
                    and type(data.get('started_at')) is int and data['started_at'] > 0
                    and isinstance(values, list) and values
                    and all(type(x) is int and x > 0 for x in values)
                    and len(values) == len(set(values))):
                result, ids = data, frozenset(values)
        except (OSError, ValueError, TypeError, KeyError):
            pass
    _stamp, _config, _ids = stamp, result, ids
    return _config


def pool_ids():
    return list(config().get('pool_ids', []))


def status(pid, now):
    cfg = config()
    if int(pid) not in _ids:
        return None
    return {'configured': True, 'available': True, 'reason': '', 'preview': True,
            'begin': int(cfg['started_at']) - 86400, 'end': 2145916800,
            'event': {'kind': 'screenshot_preview'}}
