# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\_docs\new154\langseq.json', encoding='utf-8'))
old = [tuple(x) for x in d['old']]; new = [tuple(x) for x in d['new']]
print(len(old), len(new))
# check prefix equality
n = min(len(old), len(new))
same = 0
for i in range(n):
    if old[i] == new[i]: same += 1
    else: break
print('identical prefix length', same)
print('old[%d]'%same, old[same] if same < len(old) else None)
print('new[%d]'%same, new[same] if same < len(new) else None)
# check tail
print('old tail', old[-3:])
print('new tail', new[-3:])
