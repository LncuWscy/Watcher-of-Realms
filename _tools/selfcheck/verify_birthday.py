# -*- coding: utf-8 -*-
"""生日链自检：10171 写入 → gm_profile 取回 → 10102 负载带上 tag44/45。"""
import os, sys, tempfile, json
tmp = tempfile.mkdtemp(prefix="wor_birth_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
sys.path.insert(0, r"D:\Yx\WOR\_gm")

import state, gm_profile
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True

fails = []
def check(name, cond, detail=""):
    print("   [%s] %-46s %s" % ("OK" if cond else "!!", name, detail))
    if not cond: fails.append(name)

p = gm_profile.profile()
check("新档未设置生日", not gm_profile.is_birthday_set(p), str(p.get("birth_month")))

p, first = gm_profile.set_birthday(7, 12)
check("set_birthday 首次返回 first=True", first)
check("写入后 is_birthday_set 为真", gm_profile.is_birthday_set(p), str((p["birth_month"], p["birth_day"])))
check("重读 profile 生日还在", gm_profile.profile()["birth_month"] == 7, "")

p2, first2 = gm_profile.set_birthday(3, 5)
check("改生日不再是首次（不发钻石）", not first2)
check("改后值生效", (p2["birth_month"], p2["birth_day"]) == (3, 5), "")

# 越界钳制
p3, _ = gm_profile.set_birthday(13, 40)
check("月份钳到 12 / 日钳到 31", (p3["birth_month"], p3["birth_day"]) == (12, 31), str((p3["birth_month"], p3["birth_day"])))

# 10102 负载
import role_init_v2, proto2
from sdp import parse_struct, T_POS, T_SBEG
vals = {"iUid": 10001, "sName": "Player", "iLevel": 4,
        "iBirthMonth": 12, "iBirthDay": 31, "uiBirthModifyCount": 1}
raw, _em = role_init_v2.build_payload(vals, include_empty_structs=False)
fs, _ = parse_struct(raw)
tags = [f.tag for f in fs]
check("10102 带 iBirthMonth(tag44)", 44 in tags, str(tags))
check("10102 带 iBirthDay(tag45)", 45 in tags, str(tags))
check("10102 带 uiBirthModifyCount(tag120)", 120 in tags, str(tags))
by_tag = {f.tag: f.value for f in fs}
check("tag44 值 = 12", by_tag.get(44) == 12, str(by_tag.get(44)))
check("tag45 值 = 31", by_tag.get(45) == 31, str(by_tag.get(45)))

# 未设置时不发
raw2, _em2 = role_init_v2.build_payload({"iBirthMonth": 0, "iBirthDay": 0}, include_empty_structs=False)
fs2, _ = parse_struct(raw2)
tags2 = [f.tag for f in fs2]
check("未设置时 10102 不发 tag44/45", 44 not in tags2 and 45 not in tags2, str(tags2))

# 老档迁移：只写在 meta 里
state._data["player_profile"] = {"level": 4, "name": "Player", "exp": 1}
state._data["meta"] = {"birth_month": 9, "birth_day": 9}
state._dirty = True
m = gm_profile.profile()
check("老档从 meta 迁出 9-9", (m["birth_month"], m["birth_day"]) == (9, 9), str(m))

print()
print("ALL PASS" if not fails else "FAILS: %s" % fails)
sys.exit(1 if fails else 0)
