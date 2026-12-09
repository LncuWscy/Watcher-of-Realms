# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def grab(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
for tag,p in (('OLD', r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'),
              ('NEW', r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')):
    b = grab(p)
    lay = E.parse_layout(b)
    end = lay['C'] + 8 + lay['dbs']
    tail = b[end:]
    print(tag, 'tail len', len(tail), 'hex', tail[:64].hex())
    print('   as u32:', struct.unpack_from('<%dI'%(len(tail)//4), tail, 0)[:10] if len(tail)>=4 else None)
