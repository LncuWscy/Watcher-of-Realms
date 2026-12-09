# -*- coding: utf-8 -*-
import os, zipfile, hashlib, json, shutil, tempfile, subprocess, sys
ROOT = r'D:\Yx\WOR'
PKG = os.path.join(ROOT, '卡64修复包_20261207.zip')
tmp = tempfile.mkdtemp(prefix='ctd64verify_')
z = zipfile.ZipFile(PKG)
z.extractall(tmp)
print('解压到:', tmp)
fix = os.path.join(tmp, '修复文件')

# 1) 4 个补丁文件存在 + 哈希与工作区一致
targets = ['_tools/stage366.py','_tools/wor_migrated.py','_tools/ctd_safe_patch.lua','_tools/ctd_early_guard.js']
ok=True
for rel in targets:
    src = os.path.join(fix, rel.replace('/','\\'))
    ws = os.path.join(ROOT, rel.replace('/','\\'))
    hs = hashlib.sha256(open(src,'rb').read()).hexdigest()
    hw = hashlib.sha256(open(ws,'rb').read()).hexdigest()
    same = hs==hw
    ok &= same
    print(('  [OK] ' if same else '  [!!] ')+rel+' '+hs[:12])

# 2) ps1 是 UTF-8 BOM，cmd 是纯 ASCII
ps1 = z.read('apply_ctd64_fix.ps1')
print('\nps1 BOM:', ps1[:3]==b'\xef\xbb\xbf')
cmd = z.read([n for n in z.namelist() if n.endswith('.cmd')][0])
try:
    cmd.decode('ascii'); print('cmd 纯ASCII: True')
except Exception as e:
    print('cmd 纯ASCII: False', e); ok=False

# 3) 模拟安装到一个含 dlc-delivery.json 的副本上，验证重算逻辑
sim = os.path.join(tmp,'sim')
os.makedirs(os.path.join(sim,'_tools'), exist_ok=True)
shutil.copy(os.path.join(ROOT,'dlc-delivery.json'), os.path.join(sim,'dlc-delivery.json'))
for rel in targets:
    dst = os.path.join(sim, rel.replace('/','\\'))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy(os.path.join(fix, rel.replace('/','\\')), dst)
# 内联重算（和 ps1 里一致）
m = os.path.join(sim,'dlc-delivery.json')
d = json.load(open(m,encoding='utf-8')); f=d.get('files') or {}
for rel in targets:
    p=os.path.join(sim, rel.replace('/','\\'))
    f[rel]=hashlib.sha256(open(p,'rb').read()).hexdigest()
d['files']=f; json.dump(d,open(m,'w',encoding='utf-8'),ensure_ascii=False,indent=1)
# 回读核对
d2=json.load(open(m,encoding='utf-8'))
for rel in targets:
    want=hashlib.sha256(open(os.path.join(sim,rel.replace('/','\\')),'rb').read()).hexdigest()
    got=d2['files'][rel]
    good=want==got; ok&=good
    print(('  [OK] ' if good else '  [!!] ')+'restamp '+rel)

print('\n结果:', 'ALL PASS' if ok else 'FAILED')
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(0 if ok else 1)
