"""Native campsite NPC skin ownership and manual equipment, including dwarf shop."""
import json
from pathlib import Path

import gamedata
import proto2
from sdp import parse_struct, T_POS, T_SBEG, w_vec, w_pos, w_map

raw = json.loads((Path(__file__).resolve().parents[2] / '_docs/muf_export/CampNpcSkin.json')
                 .read_text(encoding='utf-8'))
ROWS = {r[0]: dict(zip(raw['hdr'], r)) for r in raw['rows']}
BY_ITEM = {r['m_Item']: sid for sid, r in ROWS.items() if r['m_Item']}


def block():
    data = gamedata.doc().setdefault('camp_skins', {'owned': [], 'equipped': {}})
    # 老存档（D:\Yx\WOR 那版）只有 owned，没有 equipped 键；补齐再返回
    data.setdefault('owned', [])
    data.setdefault('equipped', {})
    return data


def owns(sid):
    return int(sid) in block()['owned']


def grant_item(iid):
    sid = BY_ITEM[int(iid)]
    if owns(sid):
        raise ValueError('Campsite skin already owned')
    block()['owned'].append(sid)
    return sid


def fields():
    return {'vSkinList': sorted(set(block()['owned'])),
            'mNPCSkin': {int(npc): sid for npc, sid in block()['equipped'].items()}}


def role_init_fields():
    import role_init_v2
    tags = {f['name']: f['lua_tag'] for f in role_init_v2.load_spec()}
    values = fields()
    return {'vSkinList': w_vec(tags['vSkinList'], [w_pos(0, sid) for sid in values['vSkinList']]),
            'mNPCSkin': w_map(tags['mNPCSkin'], [(w_pos(0, npc), w_pos(0, sid))
                              for npc, sid in values['mNPCSkin'].items()])}


def h_list(ctx):
    return proto2.enc_wrap(22044, fields()), 'CampsiteSkin_List'


def _requested(ctx, tag):
    fs, _ = parse_struct(ctx.get('cs') or b'\x70\x80')
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        fs = fs[0].value
    return next((int(f.value) for f in fs if f.tag == tag and f.typ == T_POS), 0)


def _operate(ctx, remove):
    import event_activity
    with event_activity._lock:
        sid = _requested(ctx, 1 if remove else 0)
        row = ROWS.get(sid)
        if (not row or not owns(sid) or (remove and
                block()['equipped'].get(str(row['m_BelongNpc'])) != sid)):
            ctx['response_code'] = 1
        else:
            npc = str(row['m_BelongNpc'])
            if remove:
                if block()['equipped'].get(npc) == sid:
                    block()['equipped'].pop(npc, None)
            else:
                block()['equipped'][npc] = sid
            gamedata.flush()
        return proto2.enc_wrap(22048 if remove else 22046, {}), 'CampsiteSkin_Operate'


HANDLERS = {22043: h_list, 22045: lambda ctx: _operate(ctx, False),
            22047: lambda ctx: _operate(ctx, True)}
