import re
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
d = open(NEW,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
i = d.find(b'newFactionLoading')
print('idx', i)
print(d[max(0,i-1200):i+1200])