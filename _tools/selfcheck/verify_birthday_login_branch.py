# -*- coding: utf-8 -*-
"""验证 dualsrv_spawn 10102 分支取生日的逻辑（不启服，只跑取数段）。"""
import os, sys, tempfile, shutil
root = r"D:\Yx\WOR"
tmp = tempfile.mkdtemp(prefix="wor_ri_")
save = os.path.join(tmp, "save.json")
shutil.copy2(os.path.join(root, "saves", "save.json"), save)
os.environ["WOR_SAVE_PATH"] = save
sys.path.insert(0, os.path.join(root, "WOR_Offline", "server"))
sys.path.insert(0, os.path.join(root, "_gm"))

import state, gm_profile, role_init_v2
from sdp import parse_struct

def login_tags():
    """复刻 dualsrv_spawn V2 分支的取值逻辑。"""
    _prof = {"name": "Player", "level": 1, "exp": 0}
    _p = gm_profile.profile()
    _prof = {"name": _p.get("name") or _prof["name"],
             "level": int(_p.get("level") or _prof["level"])}
    if gm_profile.is_birthday_set(_p):
        _prof["birth_month"] = int(_p.get("birth_month") or 0)
        _prof["birth_day"] = int(_p.get("birth_day") or 0)
    vals = {"iUid": 10001, "sName": _prof["name"], "iLevel": _prof["level"]}
    if "birth_month" in _prof:
        vals["iBirthMonth"] = _prof["birth_month"]
        vals["iBirthDay"] = _prof["birth_day"]
        vals["uiBirthModifyCount"] = int(_p.get("birth_modify_count") or 0)
    raw, _ = role_init_v2.build_payload(vals, include_empty_structs=False)
    fs, _ = parse_struct(raw)
    return {f.tag: f.value for f in fs}

fails = []
def check(name, cond, detail=""):
    print("   [%s] %-40s %s" % ("OK" if cond else "!!", name, detail))
    if not cond: fails.append(name)

t = login_tags()
check("未设置：登录包不带 tag44", 44 not in t, str(sorted(t)))
check("未设置：登录包不带 tag45", 45 not in t, str(sorted(t)))

gm_profile.set_birthday(11, 23)
t2 = login_tags()
check("已设置：登录包带 tag44=11", t2.get(44) == 11, str(sorted(t2)))
check("已设置：登录包带 tag45=23", t2.get(45) == 23, str(sorted(t2)))
check("已设置后重登不会再提示", 44 in t2 and t2[44] != 0, "")

print()
print("ALL PASS" if not fails else "FAILS: %s" % fails)
sys.exit(1 if fails else 0)
