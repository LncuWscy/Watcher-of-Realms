# -*- coding: utf-8 -*-
import os, sys, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
files = ['ActGuardingTayaLoading','Form_BattleLoading','Form_EmailLogin','Form_Login',
         'Form_SRPGBattleLoading','Form_SpecialBattleLoading','Form_TestGameLogin',
         'Form_loading_gvg_boss','LoginEntry','LoginSplash','Panel_AnniLogin','Panel_LoginTrailing',
         'SRPG_BattleLoading_04','SRPG_BattleLoading_05','SRPG_BattleLoading_06','SRPG_BattleLoading_07']
def objs(base, f):
    p = os.path.join(base, 'UI', f + '.unity3d')
    env = UnityPy.load(p)
    out = {}
    for o in env.objects:
        try:
            d = o.read(); nm = str(getattr(d, 'm_Name', '') or '')
        except Exception: nm = ''
        try: raw = o.get_raw_data()
        except Exception: raw = b''
        out[(o.type.name, nm)] = hashlib.md5(raw).hexdigest()
    return out
for f in files:
    a = objs(OURS, f); b = objs(NEW, f)
    ch = [(k, a.get(k,'')[:8], b.get(k,'')[:8]) for k in set(a)|set(b) if a.get(k) != b.get(k)]
    tex = [c for c in ch if c[0][0] in ('Texture2D','Sprite')]
    print('%-28s objs %d->%d changed %d (tex/sprite %d)' % (f, len(a), len(b), len(ch), len(tex)))
    for c in ch[:6]: print('     ', c)