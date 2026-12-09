# -*- coding: utf-8 -*-
import json, io, struct, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
f154 = json.load(io.open(r'D:\Yx\WOR\_docs\cdat_fields154.json', encoding='utf-8'))
f39  = json.load(io.open(r'D:\Yx\WOR\_docs\cdat_fields.json', encoding='utf-8'))
print('154 TwoHeadsBase', [(f['offset'],f['type'],f['name']) for f in f154.get('TwoHeadsBase',[])])
print('39  TwoHeadsBase', [(f['offset'],f['type'],f['name']) for f in f39.get('TwoHeadsBase',[])])
print()
print('154 GalleryEquip', [(f['offset'],f['type'],f['name']) for f in f154.get('GalleryEquip',[])])
print()
# raw bytes of new TwoHeadsBase row2
b = open(r'D:\Yx\WOR\_docs\new154\muf\TwoHeadsBase.bytes','rb').read()
t = delim.parse_table(b, name='TwoHeadsBase', decode=False)
print('dict', t['dict'])
for e in t['dict']:
    print(e['key'], e['off'], e['end'], b[e['off']:e['end']].hex())
