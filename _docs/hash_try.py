
# -*- coding: utf-8 -*-
def mono(s):
    h=0
    for ch in s:
        h=(31*h+ord(ch))&0xFFFFFFFF
    return h
targets = {
 'Garroq': 3538877572,
 'Galloway': 2779362684,
 'Amelia Ainsworth': 213656965,
 '高模空单位': 3843217805,
 '远古石像': 1853646361,
}
fmts = ["Unit_m_mName_{id}", "Unit_m_mName{id}", "Unit.m_mName.{id}", "m_mName_{id}", "Unit_{id}_m_mName",
        "Unit_m_mName_{id}_", "Unit::m_mName::{id}", "Unit_m_mName_{id}\n"]
ids = {'Garroq':2439,'Galloway':2422,'Amelia Ainsworth':2380}
for name,key in targets.items():
    if name in ids:
        for f in fmts:
            s=f.format(id=ids[name])
            if mono(s)==key: print("HIT mono", s)
    if mono(name)==key: print("HIT mono raw", name)
print("mono('Unit_m_mName_2439')=", mono("Unit_m_mName_2439"))
print("target Garroq key=", 3538877572)
