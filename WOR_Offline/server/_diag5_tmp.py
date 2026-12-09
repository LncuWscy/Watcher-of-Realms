import sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import gacha, actserv, gacha_preview
print('gacha_preview.pool_ids()', gacha_preview.pool_ids())
print('actserv._pool_ids()', actserv._pool_ids())
recs = actserv.activity_records()
print('activity_records count', len(recs))
for r in recs:
    print(' ', r['iActivityId'], r['sTitle'], 'prio', r.get('iActivityPriority'))
