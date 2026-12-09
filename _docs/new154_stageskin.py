# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def keys(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    t=delim.parse_table(open(p,'rb').read(), name=nm, decode=False)
    return [e['key'][0] for e in t['dict']]

# Stage by chapter
for tag,d in (('OLD',OLD),('NEW',NEW)):
    ids=keys(d,'Stage')
    c=collections.Counter(i//1000 for i in ids if isinstance(i,int))
    print(tag,'Stage total',len(ids),'chapters',len(c))
    print('   main 1001-1011:', {k:c[k] for k in sorted(c) if 1001<=k<=1011})
print()
on=set(keys(OLD,'Stage')); nn=set(keys(NEW,'Stage'))
add=sorted(nn-on)
print('new stages by chapter bucket:', dict(sorted(collections.Counter(i//1000 for i in add).items())))
print('removed stages:', sorted(on-nn))
print()
# Skin added by hero
sk_o=set(keys(OLD,'Skin')); sk_n=set(keys(NEW,'Skin'))
addsk=sorted(sk_n-sk_o)
print('added skins:', len(addsk))
print('  by hero prefix:', dict(sorted(collections.Counter(i//1000 for i in addsk).items())))
print('  list:', addsk)
print('removed skins:', sorted(sk_o-sk_n))
