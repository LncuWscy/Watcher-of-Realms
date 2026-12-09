# -*- coding: utf-8 -*-
import os, sys, json
os.environ['WOR_DUMP_CS'] = r'D:\Yx\WOR\WOR_Offline\il2cpp154\dump.cs'
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
delim.FIELDS_JSON = r'D:\Yx\WOR\_docs\cdat_fields154.json'
NEW = r'D:\Yx\WOR\_docs\new154\muf'
ok = fail = 0
fails = []
for f in sorted(os.listdir(NEW)):
    if not f.endswith('.bytes'): continue
    nm = f[:-6]
    try:
        t = delim.parse_table(open(os.path.join(NEW, f), 'rb').read(), name=nm, decode=True)
    except Exception as e:
        fail += 1; fails.append((nm, 'EXC ' + str(e)[:40])); continue
    if t['rows']: ok += 1
    else: fail += 1; fails.append((nm, (t.get('reason') or '')[:60]))
print('NEW with new fields: ok=%d fail=%d (was ok=539 fail=178)' % (ok, fail))
layout = [f for f in fails if '行布局' in f[1] or '字典区' in f[1]]
print('layout-level failures:', len(layout), '(was 35)')
for f in layout[:20]: print('   ', f[0], f[1])
