# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
def skillkeys(d):
    t=load(d,'Skill')
    return set(e['key'][0] for e in t['dict'])
o=skillkeys(OLD); n=skillkeys(NEW)
add=sorted(n-o)
print('new skill ids', len(add))
print('by prefix', dict(sorted(collections.Counter(str(k)[:4] for k in add).items())))
print('sample', add[:20])
print()
# hero 2376/2383/2390/2434 skills present?
for hid in (2376,2383,2390,2432,2434,2435,2437,2440,2446,2447,2449,2461,26501,26502):
    got=[k for k in n if str(k).startswith(str(hid))]
    print(hid, 'skills in new:', len(got), sorted(got)[:6])
