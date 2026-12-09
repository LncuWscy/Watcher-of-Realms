import re
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
d = open(OLD,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
for kw in (b'fx_ui_new_Faction_loading_spine_pub', b'fx_ui_login_fire', b'newFactionLoading', b'BG_OneYearLoginLoading'):
    idx = [m.start() for m in re.finditer(re.escape(kw), d)]
    print('===', kw, len(idx))
    for i in idx[:3]:
        print('   ...', d[max(0,i-70):i+70])