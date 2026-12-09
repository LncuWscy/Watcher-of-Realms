# -*- coding: utf-8 -*-
import io
p = r'D:\Yx\WOR\WOR_Offline\server\battle_attr.py'
src = io.open(p, encoding='utf-8').read()
old = '''def hero_name(base_id):
    u = _doc.get("unit", {}).get(str(int(base_id))) or {}
    return u.get("name") or ("未知英雄%d" % int(base_id))'''
new = '''def hero_name(base_id):
    """英雄显示名。

    ★ [2026-12-06] 先查 hero_roster 的覆盖表（hero_overrides.json）：
      官方打码位（m_mName 原文 '******'）在客户端靠语言表补名，
      服务端这边原本直读 cfg469 的 m_mName，于是 GM 面板/日志里全是星号。
    """
    bid = int(base_id)
    try:
        import hero_roster
        ov = hero_roster.override_name(bid)
        if ov:
            return ov
    except Exception:
        pass
    u = _doc.get("unit", {}).get(str(bid)) or {}
    return u.get("name") or ("未知英雄%d" % bid)'''
assert old in src, 'pattern missing'
io.open(p, 'w', encoding='utf-8').write(src.replace(old, new))
print('patched hero_name()')