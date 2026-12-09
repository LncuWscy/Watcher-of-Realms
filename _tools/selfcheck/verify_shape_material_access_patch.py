import io
import json
import os
import sys


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
TOOLS = os.path.join(ROOT, '_tools')
SERVER = os.path.join(ROOT, 'WOR_Offline', 'server')


def main():
    sys.path.insert(0, SERVER)
    import union_cfg
    rows = union_cfg.dicts('ShapeBase')
    shape_items = sorted({int(row['m_UnlockItem']) for row in rows
                          if int(row.get('m_UnlockItem') or 0)})
    assert shape_items
    assert all(70000 <= item <= 70045 for item in shape_items), shape_items

    cfg = json.load(io.open(os.path.join(SERVER, 'cfg469.json'), encoding='utf-8'))
    item_rows = {int(row[0]): row for row in cfg['tables']['Item']['rows']}
    assert all(item in item_rows for item in shape_items), shape_items

    sys.path.insert(0, TOOLS)
    from stage366 import patch_with_shop_state
    composed = patch_with_shop_state()
    assert '__WOR_SHAPE_MATERIAL_ICONS' in composed
    assert '__WOR_SHAPE_MATERIAL_ACCESS' not in composed
    assert '__WOR_SHAPE_CATALOG' in composed
    assert '__WOR_BLACK_MARKET_SHAPE' not in composed
    assert '__WOR_DWARF_SHAPE_SHOP' in composed
    official_items = {int(row['m_ItemId']): row for row in union_cfg.dicts('Item')}
    assert all(not official_items[item]['m_AccessSource'] for item in shape_items)
    assert '9970000' not in composed
    print('official shape sources: PASS (%d materials, no fabricated stage route)' % len(shape_items))


if __name__ == '__main__':
    main()
