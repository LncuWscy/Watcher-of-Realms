import sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import gamedata
print('FRESH PROCESS own_base_ids', gamedata.own_base_ids())
print('doc heroes len', len(gamedata.doc().get('heroes') or []))
