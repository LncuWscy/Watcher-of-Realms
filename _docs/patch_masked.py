# -*- coding: utf-8 -*-
import io
p = r'D:\Yx\WOR\WOR_Offline\server\hero_roster.py'
src = io.open(p, encoding='utf-8').read()
old = '''def masked(base_id):
    """名字是不是官方打码（`m_mName` 整串只有 `*`）。"""
    v = _units().get(int(base_id))
    return is_masked(v[1]) if v else False'''
new = '''def masked(base_id):
    """名字是不是官方打码（`m_mName` 整串只有 `*`）。

    ★ [2026-12-06] 有覆盖名（hero_overrides.json）的不算打码：
      客户端显示走 GetCommonText，覆盖名会顶掉星号；再按原始 m_mName 拦
      会把已经补好名字的英雄继续挡在门外。
    """
    bid = int(base_id)
    if override_name(bid):
        return False
    v = _units().get(bid)
    return is_masked(v[1]) if v else False'''
assert old in src, 'pattern missing'
io.open(p, 'w', encoding='utf-8').write(src.replace(old, new))
print('patched masked()')