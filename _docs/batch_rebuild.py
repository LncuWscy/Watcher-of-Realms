# -*- coding: utf-8 -*-
"""对 85 张表做整表重建：新端行覆盖同主键旧行，旧端独有行保留。"""
import os, sys, json, shutil
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
sys.path.insert(0, r'D:\Yx\WOR\_docs')
import rebuild_table as RT
import safety_gate as S

safe, unsafe = S.run()
unsafe_names = {t for t, _ in unsafe}
OLD = r'D:\Yx\WOR\_docs\muf.bak-pre154'
NEW = r'D:\Yx\WOR\_docs\new154\muf'
common = sorted({f[:-6] for f in os.listdir(OLD) if f.endswith('.bytes')} &
                {f[:-6] for f in os.listdir(NEW) if f.endswith('.bytes')})

done, errs = [], []
for nm in common:
    if nm in unsafe_names: continue
    # 只重建有变化的表
    try:
        import delim
        delim.FIELDS_JSON = RT.FJ_OLD
        ob = open(os.path.join(OLD, nm + '.bytes'),'rb').read()
        ot = delim.parse_table(ob, name=nm, decode=False)
        nb = open(os.path.join(NEW, nm + '.bytes'),'rb').read()
        nt = delim.parse_table(nb, name=nm, decode=False)
        if ot['row_count'] == nt['row_count']:
            # 行数相同但内容可能不同，也重建
            pass
        r = RT.rebuild_table(nm)
        if r[0] is None:
            errs.append((nm, r[1][:60])); continue
        done.append((nm, r[1]))
    except Exception as e:
        errs.append((nm, type(e).__name__ + ': ' + str(e)[:60]))
print('rebuilt %d, errors %d' % (len(done), len(errs)))
for nm, msg in done:
    if 'replaced' in msg and 'replaced 0 ' not in msg:
        print('  %-24s %s' % (nm, msg))
print()
for nm, e in errs[:15]: print('  ERR', nm, e)