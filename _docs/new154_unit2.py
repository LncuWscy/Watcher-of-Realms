# -*- coding: utf-8 -*-
import os, sys, json, io
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD = r'D:\Yx\WOR\_docs\muf'; NEW = r'D:\Yx\WOR\_docs\new154\muf'
def load(d,name):
    return delim.parse_table(open(os.path.join(d,name+'.bytes'),'rb').read(), name=name, decode=True)
o=load(OLD,'Unit'); n=load(NEW,'Unit')
hdr=[f['name'] for f in n['schema']]
oi={r[0]:r for r in o['rows']}; ni={r[0]:r for r in n['rows']}
print('Unit hdr count', len(hdr), 'old rows',len(oi),'new rows',len(ni))
added=[k for k in ni if k not in oi]; removed=[k for k in oi if k not in ni]
print('added', len(added), added[:80])
print('removed', len(removed), removed[:80])
iN=hdr.index('m_mName'); iT=hdr.index('m_Type'); iQ=hdr.index('m_Quality'); iDes=hdr.index('m_mHeroDesignation'); iProf=hdr.index('m_Profession')
print('--- added units ---')
for k in added:
    r=ni[k]; print(k, 'type',r[iT],'q',r[iQ],'prof',r[iProf],'name',repr(r[iN]),'title',repr(r[iDes]))
print('--- changed rows among common (name/type/quality) ---')
cnt=0
for k in ni:
    if k in oi and ni[k][:20]!=oi[k][:20]:
        cnt+=1
print('rows differing in first 20 cols:', cnt)
