# -*- coding: utf-8 -*-
"""端到端：10171 -> 存档 -> 10102 负载，全用线上模块。"""
import os, sys, shutil, tempfile, json
root = r"D:\Yx\WOR"
tmp = tempfile.mkdtemp(prefix="wor_e2e_")
save = os.path.join(tmp, "save.json")
shutil.copy2(os.path.join(root, "saves", "save.json"), save)
os.environ["WOR_SAVE_PATH"] = save
sys.path.insert(0, os.path.join(root, "WOR_Offline", "server"))
sys.path.insert(0, os.path.join(root, "_gm"))

import state, gm_profile, handlers, gamedata
from sdp import w_pos, w_sbeg, w_send

print("== 登录前 ==")
print("  is_birthday_set:", gm_profile.is_birthday_set())

# 客户端 10171：iMonth=7 iDay=12（SDP: 顶层 SBeg(0) 包两个 pos）
cs = w_sbeg(0) + w_pos(0, 7) + w_pos(1, 12) + w_send(0)
ctx = {}
body, label = handlers.dispatch(10171, 1, cs, ctx)
print("== 10171 应答 ==")
print("  label:", label)
print("  ctx birthday_diamond:", ctx.get("birthday_diamond"))

state.save()
state.load()
p = gm_profile.profile()
print("== 落盘后重载 ==")
print("  profile:", p)
print("  is_set:", gm_profile.is_birthday_set(p))

# 再改一次 -> 不应再送钻石
body2, label2 = handlers.dispatch(10171, 2, w_sbeg(0) + w_pos(0, 3) + w_pos(1, 5) + w_send(0), {})
print("== 第二次 10171 ==")
print("  label:", label2)
print("  modify_count:", gm_profile.profile().get("birth_modify_count"))

# 10102 负载
import role_init_v2
from sdp import parse_struct
p = gm_profile.profile()          # 取第二次修改后的最新快照
vals = {"iUid": 10001, "sName": p["name"], "iLevel": p["level"],
        "iBirthMonth": p["birth_month"], "iBirthDay": p["birth_day"],
        "uiBirthModifyCount": p.get("birth_modify_count") or 0}
raw, em = role_init_v2.build_payload(vals, include_empty_structs=False)
fs, _ = parse_struct(raw)
by = {f.tag: f.value for f in fs}
print("== 10102 下发 ==")
print("  iBirthMonth(tag44):", by.get(44))
print("  iBirthDay(tag45):", by.get(45))
print("  uiBirthModifyCount(tag120):", by.get(120))
ok = by.get(44) == 3 and by.get(45) == 5 and by.get(120) == 1
print()
print("E2E", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
