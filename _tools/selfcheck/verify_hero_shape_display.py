"""Isolated shape resources and native equip-to-battle protocol contract."""
import json
from pathlib import Path

import verify_guild_contract as G
import battle_build
import hero_shape
from sdp import parse_struct


def fields(body):
    values, end = parse_struct(body)
    assert end == len(body)
    return {field.tag: field for field in values[0].value}


def call(op, values):
    ctx = {}
    raw, label = G.handlers.dispatch(op, cs=G.proto2.enc_wrap(op, values), ctx=ctx)
    assert ctx.get('response_code', 0) == 0, label
    return fields(raw), G.handlers.post_push(ctx, op)


def main():
    gd = G.gd
    gd.load()
    gd.INF_ENABLED = False
    hero = gd.add_hero(2034)
    hero.update(iBaseId=2034, iLevel=60, iStarLevel=6, iSublimLevel=6,
                iSkinId=2034101, uiHeroShapeId=0, bIsHiddenShape=False)
    hid = hero['iHeroId']
    gd.doc()['hero_shapes'] = []
    gd.doc().setdefault('items', {})['70020'] = 1
    call(31409, {'uiHeroShapeId': 20341})
    assert gd.item_count(70020) == 0 and 20341 in hero_shape.owned()
    response, pushes = call(31403, {'uiHeroUid': hid, 'uiHeroShapeId': 20341})
    assert response[1].value == 20341 and gd.hero(hid)['uiHeroShapeId'] == 20341
    assert pushes, 'Equipped shape must refresh the native hero record'
    fight = gd.hero_fights([hid])[0]
    assert fight['uiHeroShapeId'] == 20341 and not fight['bIsHiddenShape']
    assert fight['iSkinId'] == 2034101, 'Do not replace the stored cosmetic skin'
    packet = fields(b'\x70' + G.proto2.enc_struct('CmdHeroFight', fight) + b'\x80')
    assert packet[18].value == 20341 and packet[17].value == 2034101
    fallback, end = parse_struct(b'\x70' + battle_build.hero_fight(**fight) + b'\x80')
    assert end > 0 and any(f.tag == 18 and f.value == 20341 for f in fallback[0].value)
    call(31407, {'uiHeroUid': hid, 'bHiddenFlag': 1})
    assert gd.hero_fights([hid])[0]['bIsHiddenShape'] == 1
    assert gd.hero_fights([hid])[0]['uiHeroShapeId'] == 20341
    gd.flush()
    G.state.load(G.state.SAVE_PATH)
    gd._D = None
    gd.load()
    assert gd.hero(hid)['uiHeroShapeId'] == 20341 and gd.hero(hid)['bIsHiddenShape']
    call(31405, {'uiHeroUid': hid})
    assert gd.hero_fights([hid])[0]['uiHeroShapeId'] == 0
    print('PASS: activation, equip, hidden visual mode, battle tags 17/18/19, reload and unequip')

    root = G.ROOT
    plan = json.loads((root / '_docs/shape-display-fix-20261112/isolated-plan.json').read_text())
    loader = (root / '_tools/shape_isolated_resources.lua').read_text('utf-8-sig')
    runtime_plan = root / '_docs/dlc-full-config/shape-display/isolated-plan.lua'
    assert "_docs/dlc-full-config/shape-display/isolated-plan.lua" in loader
    assert runtime_plan.read_bytes() == (root / '_docs/shape-display-fix-20261112/isolated-plan.lua').read_bytes()
    bundles = {r['key']: r for r in plan if not r['root']}
    aliases = {r['name']: r for r in plan if r['root']}
    assert len(bundles) > 30 and len(aliases) > 100
    assert len({r['key'] for r in plan}) == len(plan)
    for row in plan:
        assert all(key in bundles for key in row['deps'])
        if not row['root']:
            assert row['name'].startswith('OfflineShape/v1/') and '..' not in row['name']
            assert (root / 'Watcher of Realms_Data/StreamingAssets' / row['name']).is_file()
    skin_raw = json.loads((root / '_docs/muf_export/Skin.json').read_text())
    skins = {r[0]: dict(zip(skin_raw['hdr'], r)) for r in skin_raw['rows']}
    mappings = json.loads((root / '_docs/muf_export/ShapeSkin.json').read_text())
    open_ids = {sid for sid, cfg in hero_shape.configs().items() if hero_shape._open(cfg)}
    checked = 0
    for sid, original_skin, new_skin in mappings['rows']:
        if sid not in open_ids:
            continue
        for field in ('m_Hmodel', 'm_Lmodel'):
            name = skins[new_skin][field]
            assert name in aliases, (sid, original_skin, name)
            assert aliases[name]['deps'], name
        checked += 1
    shaders = json.loads((root / '_docs/shape-display-fix-20261112/compatible-shaders.json').read_text())
    assert 'Zgame/Characters/NewPBR/Standard' in shaders
    assert 'Zgame/Characters/PBR/BaseLit' in shaders
    print('PASS: %d open shape/cosmetic mappings, isolated dependency closure and legacy-compatible shaders' % checked)
    print('ALL PASS (temporary save only)')


if __name__ == '__main__':
    main()
