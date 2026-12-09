# -*- coding: utf-8 -*-
"""全量回灌（带安全闸）。已被安全闸判为 unsafe 的表整张跳过。"""
import os, sys, json, shutil
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
sys.path.insert(0, r'D:\Yx\WOR\_docs')
import backport154 as B
import safety_gate as S

OLD = r'D:\Yx\WOR\_docs\muf'
NEW = r'D:\Yx\WOR\_docs\new154\muf'
OUT = r'D:\Yx\WOR\_docs\backport154'

safe, unsafe = S.run()
unsafe_names = {t for t, _ in unsafe}
print('safe %d, unsafe %d' % (len(safe), len(unsafe)))

if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)

common = sorted({f[:-6] for f in os.listdir(OLD) if f.endswith('.bytes')} &
                {f[:-6] for f in os.listdir(NEW) if f.endswith('.bytes')})

done, skipped_unsafe, errors, verify_bad = [], [], [], []
for nm in common:
    if nm in unsafe_names:
        skipped_unsafe.append(nm); continue
    try:
        d = B.backport(nm, dry=True)
    except Exception as e:
        errors.append((nm, 'DRY ' + str(e)[:60])); continue
    if d[0] != 'DRY' or 'add 0 rows' in d[2]:
        continue
    try:
        r = B.backport(nm)
    except Exception as e:
        errors.append((nm, 'RUN ' + str(e)[:60])); continue
    if r[0] != 'OK':
        errors.append((nm, r[0] + ' ' + r[2][:60])); continue
    v = B.verify(nm)
    done.append((nm, r[2]))
    txt = v[2]
    if 'old_intact' in txt:
        a = txt.split('old_intact=')[1].split(' ')[0]
        x, y = a.split('/')
        if x != y:
            verify_bad.append((nm, txt))

print()
print('backported %d, skipped(unsafe) %d, errors %d, verify_bad %d' % (
    len(done), len(skipped_unsafe), len(errors), len(verify_bad)))
print()
for nm, msg in done:
    print('  %-26s %s' % (nm, msg))
print()
if errors:
    print('--- errors ---')
    for nm, e in errors: print('  ', nm, e)
if verify_bad:
    print('--- verify bad ---')
    for nm, v in verify_bad: print('  ', nm, v)

json.dump({'done': done, 'skipped_unsafe': skipped_unsafe, 'errors': errors,
           'verify_bad': verify_bad},
          open(os.path.join(OUT, '_report.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)
