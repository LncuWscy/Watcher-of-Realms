# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
cfg=json.load(open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json',encoding='utf-8'))
uh=cfg['tables']['Unit']['hdr']; ur=cfg['tables']['Unit']['rows']
iN=uh.index('m_mName'); iID=uh.index('m_ID')
nm={r[iID]:r[iN] for r in ur}
for i in (2901,2902,2903,2904,2905,2906,26501,26502,26503,26504,26505,26506,16745,16750,8066,24341,229611,15114):
    print(i, repr(nm.get(i)))
print()
# DLC tables
print('=== DLC108SecretStage rows ===')
t=load(NEW,'DLC108SecretStage')
print(' keys', [e['key'] for e in t['dict']])
print(' pool', t['pool'][:10])
print()
print('=== DLCEvent removed/new ids ===')
a=set(e['key'][0] for e in load(OLD,'DLCEvent')['dict'])
b=set(e['key'][0] for e in load(NEW,'DLCEvent')['dict'])
print(' removed', sorted(a-b)[:20], 'added', sorted(b-a)[:20])
print()
print('=== DLCConfig keys diff ===')
print(' old', [r.get('Config') for r in load(OLD,'DLCConfig')['rows']])
print(' new', [r.get('Config') for r in load(NEW,'DLCConfig')['rows']])
