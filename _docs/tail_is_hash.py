
# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def grab(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return d.m_Name, (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
name,b = grab(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
lay = E.parse_layout(b)
C,per = lay['C'], lay['dbs']//lay['ec']
ents={}
for i in range(lay['ec']):
    k, off = struct.unpack_from("<II", b, C+8+per*i)
    ents[k]=off
print("main keys", len(ents))
TAIL = [(b'Skill_mBuffName_234899_3', 825700606),
 (b'Skill_mBuffName_243501_2', 3735668461),
 (b'Skill_mBuffName_5004119_1', 2450646081),
 (b'Skill_mSkillName_3991894_1', 1355693380),
 (b'Skill_mSkillSimpleDesc_228999_2', 2563513623),
 (b'Skill_mSkillSimpleDesc_228999_3', 2563513624),
 (b'Skin_mSourceDesc_19030000', 2870007203),
 (b'Skin_mSourceDesc_19040000', 2870001691),
 (b'Skin_mSourceDesc_19041000', 161321312),
 (b'Skin_mSourceDesc_19051000', 161320290),
 (b'Story_mHeroName_903600101_2', 1038779108)]
for k,v in TAIL:
    print("%-38s -> %10d  inMain=%s  value=%r" % (k.decode(), v, v in ents, (lay['pool'][struct.unpack_from('<I',b,ents[v])[0]] if v in ents and struct.unpack_from('<I',b,ents[v])[0] < len(lay['pool']) else None)))
