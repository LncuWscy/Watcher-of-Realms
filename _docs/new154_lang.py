# -*- coding: utf-8 -*-
import os, sys, json, io
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW = r'D:\Yx\WOR\_docs\new154\muf'
for nm in ('MultiLanguage','InitLangTxt','LanguageEnumMap','CommonText','MultiLanguagelimit'):
    p=os.path.join(NEW,nm+'.bytes')
    if not os.path.exists(p): print(nm,'missing'); continue
    t=delim.parse_table(open(p,'rb').read(), name=nm, decode=True)
    print('===',nm,'rows',len(t['rows']),'reason',t['reason'],'keytypes',t['dict_key_types'])
    print(' schema', [(f['name'],f['kind']) for f in (t['schema'] or [])][:10])
    for r in t['rows'][:3]:
        print('  ', json.dumps(r, ensure_ascii=False)[:300])
