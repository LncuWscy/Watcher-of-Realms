# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\_docs\new154\schema_diff.json', encoding='utf-8'))
added = dict(d['added'])
for t in ('TwoHeadsBase','GalleryEquip','GalleryScore','ShapeBase','HeroShape'):
    print(t, 'added fields:', added.get(t))
