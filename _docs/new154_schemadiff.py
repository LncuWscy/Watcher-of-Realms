# -*- coding: utf-8 -*-
import os, sys, json, io, re
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim

def schema_of(dump_path):
    txt = io.open(dump_path, encoding='utf-8', errors='replace').read()
    out = {}
    for m in re.finditer(r"public class CData_(\w+)_Element\b[^\n]*\n\{(.*?)\n\}", txt, re.S):
        fs = [(int(o, 16), t, n) for t, n, o in re.findall(
            r"^\tpublic ([A-Za-z0-9_\[\]<>\.]+) ([A-Za-z_]\w*); // (0x[0-9a-fA-F]+)$", m.group(2), re.M)]
        fs = [(o, t, n) for (o, t, n) in fs if o != 0x10]
        if fs:
            out[m.group(1)] = sorted(fs)
    return out

OLD = schema_of(r'D:\Yx\WOR\WOR_Offline\il2cpp\out\dump.cs')
NEW = schema_of(r'D:\Yx\WOR\WOR_Offline\il2cpp154\dump.cs')
print('old tables', len(OLD), 'new tables', len(NEW))

same, added, removed, newonly, oldonly = [], [], [], [], []
for t in sorted(set(OLD) | set(NEW)):
    o = OLD.get(t); n = NEW.get(t)
    if o is None: newonly.append(t); continue
    if n is None: oldonly.append(t); continue
    if o == n: same.append(t); continue
    on = {x[2] for x in o}; nn = {x[2] for x in n}
    added.append((t, sorted(nn - on)))
    removed.append((t, sorted(on - nn)))

print()
print('IDENTICAL schema:', len(same))
print('ADDED fields:', len(added))
print('REMOVED fields:', len(removed))
print('new-only tables:', len(newonly), 'old-only:', len(oldonly))

json.dump({'same': same, 'added': added, 'removed': removed, 'newonly': newonly, 'oldonly': oldonly},
          io.open(r'D:\Yx\WOR\_docs\new154\schema_diff.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)

print()
print('--- tables we care about ---')
for t in ('Unit','Item','Skin','Stage','StageWave','Skill','Chapter','Lottery','Shop','Func',
          'HeroShape','ShapeBase','ShapeSkin','HeroAdvanced','Awakening','Quest','DropGroup',
          'StageStarConditions','EquipBase','Artifact','RoleHead','RoleHeadFrame','ChatFrame'):
    o = OLD.get(t); n = NEW.get(t)
    if o is None or n is None: print('%-20s MISSING' % t); continue
    on = {x[2] for x in o}; nn = {x[2] for x in n}
    st = 'SAME' if o == n else ('+%s -%s' % (sorted(nn-on), sorted(on-nn)))
    print('%-20s %s' % (t, st))
