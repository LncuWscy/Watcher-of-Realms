"""Authoritative basic hero-shape ownership, activation and dressing protocols."""
import functools
import time

import builders
import equip_proto as P
import gamedata
import hero_growth
import proto2
import union_cfg


@functools.lru_cache(maxsize=1)
def configs():
    return union_cfg.by_key('ShapeBase', 'm_ShapeID')


def owned():
    return set(int(x) for x in gamedata.doc().get('hero_shapes', []))


def _cfg(sid):
    cfg = configs().get(sid)
    if not cfg or not int(cfg.get('m_UnlockItem') or 0):
        raise ValueError('unknown hero shape')
    return cfg


def _eligible(hero):
    return (int(hero.get('iStarLevel') or 0) >= 6
            and int(hero.get('iSublimLevel') or 0) >= 6
            and int(hero.get('iLevel') or 0) >= 60)


def _hero(hid, sid=None):
    hero = gamedata.hero(hid)
    if not hero:
        raise ValueError('hero does not exist')
    if sid and int(hero['iBaseId']) != int(_cfg(sid)['m_HeroID']):
        raise ValueError('shape belongs to a different hero')
    return hero


def _open(cfg):
    import os
    from datetime import datetime
    zone = int(os.environ.get('WOR_ZONE_ID', '60059'))
    for suffix in 'ABCD':
        raw = str(cfg.get('m_OpenServer' + suffix) or '')
        for part in raw.replace(';', ',').split(','):
            if not part.strip():
                continue
            span = part.split('-')
            lo, hi = int(span[0]), int(span[-1])
            if lo <= zone <= hi:
                start = str(cfg.get('m_OpenTime' + suffix) or '0')
                if start == '0':
                    return True
                if start == '1':
                    return False
                try:
                    return time.time() >= datetime.fromisoformat(start).timestamp()
                except ValueError:
                    return False
    return False


def _refresh(ctx, hero):
    hero_growth._refresh_power(hero)
    ctx.setdefault('hero_shape_heroes', []).append(int(hero['iHeroId']))


def h_list(ctx):
    return proto2.enc_wrap(31402, {'vAllShapeData': proto2.force0(sorted(owned()))}), 'HeroShape ownership list'


def h_unlock(ctx):
    sid = P._int(P._top(ctx.get('cs') or b''), 0)
    cfg = _cfg(sid)
    ids = owned()
    if sid not in ids:
        if not _open(cfg):
            raise ValueError('shape not yet open for this server')
        heroes = [h for h in gamedata.heroes() if int(h['iBaseId']) == int(cfg['m_HeroID'])]
        if not any(_eligible(h) for h in heroes):
            raise ValueError('shape requires level 60, six stars and promotion six')
        iid = int(cfg['m_UnlockItem'])
        if gamedata.item_count(iid) < 1:
            raise ValueError('shape activation material missing')
        gamedata.add_item(iid, -1)
        ids.add(sid)
        gamedata.doc()['hero_shapes'] = sorted(ids)
        ctx.setdefault('hero_shape_cost', []).append((iid, -1))
        ctx.setdefault('hero_shape_unlocked', []).append(sid)
        gamedata.flush()
    return proto2.enc_wrap(31410, {'uiHeroShapeId': sid}), 'HeroShape activated (%d)' % sid


def h_dress(ctx):
    top = P._top(ctx.get('cs') or b'')
    hid, sid = P._int(top, 0), P._int(top, 1)
    hero = _hero(hid, sid)
    if not sid or sid not in owned() or not _eligible(hero):
        raise ValueError('shape is locked or hero requirements unmet')
    hero['uiHeroShapeId'] = sid
    _refresh(ctx, hero)
    gamedata.flush()
    return proto2.enc_wrap(31404, {'uiHeroUid': hid, 'uiHeroShapeId': sid}), 'HeroShape dressed'


def h_undress(ctx):
    hid = P._int(P._top(ctx.get('cs') or b''), 0)
    hero = _hero(hid)
    hero['uiHeroShapeId'] = 0
    _refresh(ctx, hero)
    gamedata.flush()
    return proto2.enc_wrap(31406, {'uiHeroUid': hid}), 'HeroShape undressed'


def h_hide(ctx):
    top = P._top(ctx.get('cs') or b'')
    hid, hidden = P._int(top, 0), bool(P._int(top, 1))
    hero = _hero(hid)
    hero['bIsHiddenShape'] = hidden
    _refresh(ctx, hero)
    gamedata.flush()
    return proto2.enc_wrap(31408, {'uiHeroUid': hid, 'bHiddenFlag': proto2.force0(int(hidden))}), 'HeroShape visual mode'


def pushes(op, ctx):
    out = []
    cost = ctx.pop('hero_shape_cost', [])
    if cost:
        out.extend(builders.reward_pushes(cost))
    ids = ctx.pop('hero_shape_unlocked', [])
    if ids:
        out.append((20352, proto2.enc_wrap(20352, {
            'vShapeInfos': proto2.force0(ids),
            'vDelShapeIds': [],
        }), 'HeroShape ownership update'))
    heroes = ctx.pop('hero_shape_heroes', [])
    if heroes:
        out.extend(hero_growth.push_bodies(sorted(set(heroes))))
    return out


def _guard(fn):
    def run(ctx):
        with gamedata._lock:
            try:
                return fn(ctx)
            except (ValueError, KeyError) as exc:
                ctx['response_code'] = 1
                return proto2.enc_wrap(ctx['op'] + 1, {}), 'HeroShape denied: %s' % exc
    return run


HANDLERS = {op: _guard(fn) for op, fn in {
    31401: h_list, 31403: h_dress, 31405: h_undress,
    31407: h_hide, 31409: h_unlock}.items()}
