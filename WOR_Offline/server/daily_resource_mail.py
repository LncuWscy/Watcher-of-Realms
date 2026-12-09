"""Account-local daily mail, Shanghai midnight with persistent catch-up receipts."""
import copy
from datetime import date, datetime, time as day_time, timedelta, timezone
import functools
import json
from pathlib import Path
import threading
import time

import builders
import gamedata as G
import state

CONFIG = Path(__file__).with_suffix('.json')
_worker = None
_worker_lock = threading.Lock()
_stop = threading.Event()


@functools.lru_cache(maxsize=1)
def config():
    with CONFIG.open(encoding='utf-8') as stream:
        value = json.load(stream)
    date.fromisoformat(value['start_date'])
    assert value['rule_id'] and value['title'] and value['utc_offset_hours'] == 8
    assert value['items'] and all(int(i) > 0 and int(n) > 0 for i, n in value['items'])
    return value


def _restore(snapshot):
    G.doc().clear()
    G.doc().update(snapshot)
    state.set_if_changed('player', snapshot)


def ensure_due(now=None):
    cfg = config()
    if not cfg['enabled']:
        return []
    zone = timezone(timedelta(hours=cfg['utc_offset_hours']))
    today = datetime.fromtimestamp(time.time() if now is None else now, zone).date()
    start = date.fromisoformat(cfg['start_date'])
    if today < start:
        return []
    # Guild actions snapshot the whole player document for rollback, so share
    # their outer lock before touching the mail and its receipt atomically.
    import union_service
    with union_service.LOCK, G._lock:
        doc = G.doc()
        ledger = doc.get('scheduled_mail', {}).get(cfg['rule_id'], {})
        # First activation is the account's first day on this rule, never the
        # installation date of another account. New saves cannot collect mail
        # for dates before they existed.
        last = date.fromisoformat(ledger['last_date']) if ledger.get('last_date') else today - timedelta(days=1)
        if last >= today:
            return []
        snapshot = copy.deepcopy(doc)
        created = []
        try:
            ledger = doc.setdefault('scheduled_mail', {}).setdefault(cfg['rule_id'], {})
            ledger.setdefault('activation_date', today.isoformat())
            cursor = max(start, last + timedelta(days=1))
            while cursor <= today:
                # The saved ledger prevents reissuing claimed/deleted mail.
                # Source markers additionally tolerate an older partial migration.
                existing = next((m for m in G.mail_box()
                    if m.get('schedule_rule') == cfg['rule_id'] and m.get('schedule_date') == cursor.isoformat()), None)
                if existing is None:
                    mail = G.add_mail(title=cfg['title'], content=cfg['content'], items=cfg['items'])
                    mail.update(schedule_rule=cfg['rule_id'], schedule_date=cursor.isoformat(),
                                allow_energy_overcap=True,
                                iTime=int(datetime.combine(cursor, day_time(), zone).timestamp()))
                    created.append(mail['iMailId'])
                ledger.update(last_date=cursor.isoformat(), last_mail_id=(existing or mail)['iMailId'])
                cursor += timedelta(days=1)
            G.flush()
        except Exception:
            _restore(snapshot)
            raise
        return created


def claim(mail):
    """Only scheduled resource mail uses this transactional over-cap claim path."""
    with G._lock:
        if mail.get('claimed'):
            return None
        snapshot = copy.deepcopy(G.doc())
        try:
            for iid, amount in mail.get('items') or []:
                G.add_item(iid, amount, allow_energy_overcap=True)
            mail['claimed'] = True
            G.flush()
        except Exception:
            _restore(snapshot)
            raise
        return mail.get('items') or []


def _run(notify):
    while not _stop.is_set():
        try:
            created = ensure_due()
            if created and notify:
                notify(20011, builders.push_new_mail(title=config()['title'],
                       auto_pull=True, has_item=True))
        except Exception as exc:
            print('[daily_resource_mail] delivery deferred: %r' % (exc,), flush=True)
        _stop.wait(1.0)


def start(notify=None):
    global _worker
    with _worker_lock:
        if _worker is not None and _worker.is_alive():
            return _worker
        _stop.clear()
        _worker = threading.Thread(target=_run, args=(notify,), name='daily-resource-mail', daemon=True)
        _worker.start()
        return _worker


def stop():
    _stop.set()
    if _worker is not None:
        _worker.join(timeout=5)
