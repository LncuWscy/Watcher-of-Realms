# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E
NEW = r'D:\Yx\WOR\_docs\new154\muf'
b = open(os.path.join(NEW,'GalleryEquip.bytes'),'rb').read()
lay = E.parse_layout(b)
print('ec', lay['ec'], 'dbs', lay['dbs'], 'per', lay['dbs']//lay['ec'], 'flags2', lay['flags2'], 'A', lay['A'])
per = lay['dbs']//lay['ec']
for i in range(min(6, lay['ec'])):
    print(' entry', struct.unpack_from('<%dI'%(per//4), b, lay['C']+8+per*i))
