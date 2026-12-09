# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import equip_cfg, equip_rank
cfg=equip_cfg.cfg(); suit=cfg["suit"]; eqb=cfg["equip_base"]
d=json.load(open(r"D:\Yx\WOR\WOR_Offline\server\cfg469.json",encoding="utf-8"))
t=d["tables"]["Item"]; hdr=t["hdr"]; rows=t["rows"]; ni=hdr.index("m_mItemName")
names={int(r[hdr.index("m_ItemId")]):str(r[ni]) for r in rows}
# exact name search
print("=== exact 血脉龙炎 / 血炎龙裔 ===")
for iid,nm in sorted(names.items()):
    if "血脉龙炎" in nm or "血炎龙裔" in nm or "龙炎" in nm:
        print(" ",iid,nm)
# all items in the 3 G suits
for sid in [711900,712000,723000]:
    s=suit.get(str(sid)) or suit.get(sid) or {}
    print("=== suit",sid,s.get("m_SuitIcon"),"===")
    ids=sorted(int(i) for i in eqb if int((eqb[i] or {}).get("m_EquipSuitid") or 0)==sid)
    print("  itemIds:",ids)
    print("  named:",[(i,names.get(i,"")) for i in ids[:8]])
    print("  current star/q:",set((equip_rank.star_for(i),equip_rank.quality_of_star(equip_rank.star_for(i))) for i in ids))