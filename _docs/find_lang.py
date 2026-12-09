# -*- coding: utf-8 -*-
"""在 1.6.54 的 AllLanguageCN 里找 2439 的技能名/描述文本，反推真实键模板。"""
import sys, struct
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
import glob, os
cands = glob.glob(r'D:\Yx\WOR\_docs\new154\muf\AllLanguage*.bytes') + glob.glob(r'D:\Yx\WOR\_docs\muf\AllLanguage*.bytes')
print(cands)
