# -*- coding: utf-8 -*-
"""ActivityType 44 shop activity from the official client cache.

The client owns the shop UI. Its product types, shelves, names, art, prices
and products must therefore come from the matching official activity record.
Do not synthesize categories from CData_Shop here.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import shop_official


ACT_TYPE_SHOP = shop_official.ACTIVITY_TYPE
ACT_ID_SHOP = shop_official.ACTIVITY_ID
SHOP_BEGIN = 1577836800
SHOP_END = 2145916799


def _encode(field):
    import struct
    import sdp
    tag, typ, value = field.tag, field.typ, field.value
    header = sdp.w_header(tag, typ)
    if typ in (sdp.T_POS, sdp.T_NEG):
        return header + sdp.w_varint(abs(value))
    if typ in (sdp.T_F32, sdp.T_F64):
        return header + struct.pack('<I' if typ == sdp.T_F32 else '<Q', value)
    if typ == sdp.T_STR:
        return sdp.w_str(tag, value)
    if typ in (sdp.T_VEC, sdp.T_MAP):
        count, items = value
        return header + sdp.w_varint(count) + b''.join(map(_encode, items))
    if typ == sdp.T_SBEG:
        return header + b''.join(map(_encode, value)) + sdp.w_send()
    raise ValueError('Unsupported shop field type')


def extend_expired_products(blob, now=None):
    """Keep client-side sale windows open for products the server still sells.

    The client checks each product's endTime (tag 6) from this record before
    sending 11755 and shows "活动已过期" when it has passed.  Historical skin
    offers (e.g. shelf 1701) are intentionally on sale offline, so their
    windows are extended to SHOP_END.  Products the server does not sell keep
    their official dates.
    """
    import time
    import sdp
    import shop_sys
    now = int(time.time() if now is None else now)
    selling = {int(p['productId']) for p in shop_sys.catalog()}
    fields = shop_official._top(blob)
    changed = 0
    for _type_id, group in shop_official._pairs(fields, 0):
        products = shop_official._struct_value(shop_official._field(group.value, 1))
        for pid, product in shop_official._pairs(products, 0):
            if pid.typ != sdp.T_POS or int(pid.value) not in selling:
                continue
            end = shop_official._field(product.value, 6)
            if end is not None and end.typ == sdp.T_POS and 0 < int(end.value) < now:
                end.value = SHOP_END
                changed += 1
            if int(pid.value) == shop_sys.CASSANDRA_STATUE_PRODUCT_ID:
                for tag, number in ((18, 4), (19, 1)):
                    field = shop_official._field(product.value, tag)
                    if field is None:
                        added, _ = sdp.parse_struct(sdp.w_pos(tag, number))
                        product.value.extend(added)
                        changed += 1
                    elif field.value != number:
                        field.typ, field.value = sdp.T_POS, number
                        changed += 1
    changed += _open_skin_phase(fields, now, selling)
    if not changed:
        return blob
    return sdp.w_sbeg(0) + b''.join(map(_encode, fields)) + sdp.w_send()


def _open_skin_phase(fields, now, selling):
    """Make every on-sale skin-store product buyable in the client.

    Form_SkinBuyPopUp calls ActivityData_Shop.CheckSkinShopHasProduct, which
    only accepts products listed in the *current* phase of
    mEveryPhaseSkinShopConfig (CommonParam tag 5: {0:begin, 1:end,
    2:vProductId}).  Anything else shows "活动已过期" without contacting the
    server.  Offline, every skin the server sells must be in the open phase,
    and the phase must not run out.
    """
    import copy
    import sdp
    phases = shop_official._pairs(fields, 5)
    if not phases:
        return 0
    rows = []
    for _key, phase in phases:
        f = {x.tag: x for x in phase.value}
        if all(t in f for t in (0, 1, 2)) and f[2].typ == sdp.T_VEC:
            rows.append(f)
    if not rows:
        return 0
    listed = {int(e.value) for f in rows for e in f[2].value[1] if e.typ == sdp.T_POS}
    shelves = {int(p['shelfId']) for p in shop_sys_catalog() if int(p['productId']) in listed}
    wanted = [int(p['productId']) for p in shop_sys_catalog()
              if int(p['shelfId']) in shelves and int(p['productId']) in selling]
    active = [f for f in rows if int(f[0].value) <= now <= int(f[1].value)]
    target = active[0] if active else max(rows, key=lambda f: int(f[1].value))
    changed = 0
    if int(target[0].value) > now:
        target[0].value = now
        changed += 1
    if int(target[1].value) < SHOP_END:
        target[1].value = SHOP_END
        changed += 1
    count, items = target[2].value
    have = {int(e.value) for e in items if e.typ == sdp.T_POS}
    template = next(e for e in items if e.typ == sdp.T_POS) if items else None
    for pid in wanted:
        if pid in have or template is None:
            continue
        item = copy.copy(template)
        item.value = pid
        items.append(item)
        have.add(pid)
        changed += 1
    target[2].value = (len(items), items)
    return changed


def shop_sys_catalog():
    import shop_sys
    return shop_sys.catalog()


def activity_record(limit=0, now=None, minimal=None, level=None):
    """Return official definitions with active pass SKU dates rebased.

    Keep all categories/products intact so client activity data agrees with
    Cmd_Shop_GetList_SC. Only the selected monthly pass dates may change.
    """
    del limit, minimal, level
    if os.environ.get("WOR_SHOP_ACT", "1") != "1":
        return None
    import battle_pass
    record = battle_pass.rebase_shop_record(shop_official.activity_record(), now)
    import got_artifact_shop
    record = got_artifact_shop.extend_record(record)
    try:
        record['sCommParamSdp'] = extend_expired_products(record['sCommParamSdp'], now)
    except Exception as e:  # noqa: BLE001
        print('[shop] 过期商品时间重写失败（保持原记录）: %r' % (e,), file=sys.stderr)
    record.update(iBeginTime=SHOP_BEGIN, iEndTime=SHOP_END,
                  iShowTimeBegin=SHOP_BEGIN, iShowTimeEnd=SHOP_END,
                  iShowActivityControl=1)
    return record


def activity_status(now=None):
    del now
    if os.environ.get("WOR_SHOP_ACT", "1") != "1":
        return None
    return shop_official.activity_status()


def _selftest():
    rec = activity_record()
    stats = shop_official.stats()
    assert rec["iActivityId"] == ACT_ID_SHOP
    assert rec["iActivityType"] == ACT_TYPE_SHOP
    assert rec["sCommParamSdp"]
    assert rec["sClientParamSdp"]
    assert stats["products"] == 808
    assert stats["activeProducts"] > 0
    print(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
