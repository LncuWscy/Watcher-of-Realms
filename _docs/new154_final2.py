# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'
def load(nm):
    return delim.parse_table(open(os.path.join(NEW,nm+'.bytes'),'rb').read(), name=nm, decode=True)
cfg=json.load(open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json',encoding='utf-8'))
uh=cfg['tables']['Unit']['hdr']; ur=cfg['tables']['Unit']['rows']
iN=uh.index('m_mName'); iID=uh.index('m_ID')
nm={r[iID]:r[iN] for r in ur}
print('names of shape heroes:', {i:nm.get(i) for i in (2119,2132,2174,2250,21191,21321,21741,22501)})
print()
u=load('Unit'); ui={r['m_ID']:r for r in u['rows']}
print('=== 2376/2383/2390 existence in Unit (type) ===')
for i in (2376,2383,2390,2432,2434,2435,2436,2437,2439,2440,2446,2447,2449,2461,26501,26506,16745,16750,8066,24341,229611,15114,15117):
    r=ui.get(i)
    print('  %-7d type=%-3s q=%-2s prof=%-4s camp=%-2s skin=%-10s' % (i, r.get('m_Type') if r else '-', r.get('m_Quality') if r else '-',
          r.get('m_Profession') if r else '-', r.get('m_Camp') if r else '-', r.get('m_SkinId') if r else '-'))
print()
print('=== LittleSkeleton pool names ===')
for t in ('LittleSkeletonBook','LittleSkeletonMercenary','SkeletonUnit'):
    tt=load(t)
    print(t, 'keys', [e['key'][0] for e in tt['dict']][:8])
