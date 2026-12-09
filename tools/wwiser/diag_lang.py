import subprocess,sys,re,os,hashlib
os.chdir(os.path.dirname(os.path.abspath(__file__)))
ww='wwiser.py'
AUDIO_LOCAL=r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Audio'
AUDIO_CN=r'F:\Yx\222\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Audio'
LANG={3948448560:'Chinese(PRC)',684519430:'English(US)',218471146:'Chinese(HK)',2983963595:'Chinese(TW)'}
def langid(bnk):
    subprocess.run([sys.executable,ww,bnk,'-d','txt'],capture_output=True)
    s=open('banks.txt',encoding='utf8',errors='ignore').read()
    m=re.search(r'dwLanguageID = (\d+)',s)
    return int(m.group(1)) if m else None
def md5(p):
    h=hashlib.md5()
    with open(p,'rb') as f:
        for c in iter(lambda:f.read(1<<20),b''):h.update(c)
    return h.hexdigest()
tests={
 'LOCAL139_root':os.path.join(AUDIO_LOCAL,'hero_2001_vo.bnk'),
 'CN_root':os.path.join(AUDIO_CN,'hero_2001_vo.bnk'),
 'CN_us':os.path.join(AUDIO_CN,'us','hero_2001_vo.bnk'),
}
for k,v in tests.items():
    print('===',k,'===')
    if not os.path.exists(v): print('  MISSING'); continue
    lid=langid(v)
    print('  size',os.path.getsize(v),'langID',lid,LANG.get(lid,'?'))
    print('  md5',md5(v))
def stat(d):
    if not os.path.isdir(d): return 'MISSING'
    fs=[f for f in os.listdir(d) if f.lower().endswith('_vo.bnk')]
    sz=sum(os.path.getsize(os.path.join(d,f)) for f in fs)
    return f'vo_bnk={len(fs)} MB={sz/1048576:.1f}'
print('=== 目录统计 ===')
for k,d in [('LOCAL139',AUDIO_LOCAL),('CN_root',AUDIO_CN),('CN_us',os.path.join(AUDIO_CN,'us'))]:
    print(k,stat(d))
