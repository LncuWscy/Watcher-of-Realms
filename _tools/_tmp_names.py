# -*- coding: utf-8 -*-
"""从 gacha_names.json / cfg_gacha.json 找英雄中文名，定位「白夫人」。"""
import sys, os, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")

for p in (r"D:\Yx\WOR\WOR_Offline\server\gacha_names.json",
          r"D:\Yx\WOR\_docs\gacha\cfg_gacha.json"):
    print(p, "exists:", os.path.isfile(p))
    if os.path.isfile(p):
        d = json.load(open(p, encoding='utf-8'))
        print("   keys:", list(d)[:6] if isinstance(d, dict) else type(d))
        s = json.dumps(d, ensure_ascii=False)
        for kw in ("白夫人", "白", "远古"):
            print("   contains %r:" % kw, kw in s)
        if "白夫人" in s:
            i = s.find("白夫人")
            print("   ctx:", s[max(0,i-200):i+120])
        print()
