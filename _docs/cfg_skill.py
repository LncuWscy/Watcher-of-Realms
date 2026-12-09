
# -*- coding: utf-8 -*-
import json
d = json.load(open(r"D:\Yx\WOR\WOR_Offline\server\cfg469.json", encoding="utf-8"))
t = d["tables"]["Skill"]
hdr = t["hdr"]; rows = t["rows"]
idx = {h:i for i,h in enumerate(hdr)}
print("Skill rows", len(rows))
want = {226401,226402,243901,243903,243930,237701,238001,242201,236901,234701}
for r in rows:
    sid = r[idx["m_ID"]]
    if sid in want:
        print(sid, "name=", repr(r[idx["m_mSkillName"]])[:60], "desc=", repr(r[idx["m_mSkillDesc"]])[:60])
