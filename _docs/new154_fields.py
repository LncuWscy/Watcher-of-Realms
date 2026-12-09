# -*- coding: utf-8 -*-
import os, sys, json, io, re
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim

DUMP = r'D:\Yx\WOR\WOR_Offline\il2cpp154\dump.cs'
txt = io.open(DUMP, encoding='utf-8', errors='replace').read()
print('dump size', len(txt))

fields = {}
keys = {}
for m in re.finditer(r"public class CData_(\w+)_Element\b[^\n]*\n\{(.*?)\n\}", txt, re.S):
    fs = [(int(o, 16), t, n) for t, n, o in re.findall(
        r"^\tpublic ([A-Za-z0-9_\[\]<>\.]+) ([A-Za-z_]\w*); // (0x[0-9a-fA-F]+)$", m.group(2), re.M)]
    if fs:
        fields[m.group(1)] = sorted(fs)
for a, t in re.findall(r"private bool _addItem\(([^)]*?),\s*CData_(\w+)_Element", txt):
    keys.setdefault(t, [x.split()[1] for x in a.split(",")])
print('tables with fields', len(fields), 'with keys', len(keys))

OUT = r'D:\Yx\WOR\_docs\cdat_fields154.json'
doc = {}
for t, fs in fields.items():
    doc[t] = [{'offset': o, 'type': ty, 'name': n} for (o, ty, n) in fs]
json.dump(doc, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
print('wrote', OUT, len(doc))

# old one for comparison
old = json.load(io.open(r'D:\Yx\WOR\_docs\cdat_fields.json', encoding='utf-8'))
print('old tables', len(old))
print('new-only tables', sorted(set(doc) - set(old))[:20])
print('missing vs old', sorted(set(old) - set(doc))[:10])

# field diff for key tables
for t in ('Stage','Skin','StageWave','HeroShape','ShapeBase','TwoHeadsBase','Unit','Item','Skill'):
    o = {f['name']: f['offset'] for f in old.get(t, [])}
    n = {f['name']: f['offset'] for f in doc.get(t, [])}
    if not o or not n: 
        print(t, 'missing in one side', bool(o), bool(n)); continue
    added = [k for k in n if k not in o]
    removed = [k for k in o if k not in n]
    print('%-14s old=%-3d new=%-3d +%s -%s' % (t, len(o), len(n), added, removed))
