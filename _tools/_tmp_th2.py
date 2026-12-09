# -*- coding: utf-8 -*-
"""从 AllLanguageCN 里找「闪电」+「锤」的条目。"""
import sys, re
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
p = r"D:\Yx\WOR\_docs\muf\AllLanguageCN.bytes"
b = open(p, 'rb').read()
print("表大小:", len(b))

for kw in ("闪电", "锤"):
    print()
    print("=== 关键词:", kw)
    kb = kw.encode('utf-8')
    for i, m in enumerate(re.finditer(re.escape(kb), b)):
        if i >= 8: break
        s = m.start()
        seg = b[max(0, s-60):s+80]
        try:
            txt = seg.decode('utf-8', 'ignore')
        except Exception:
            txt = str(seg)
        print("   @%d: %s" % (s, txt.replace('\x00', '·')))
