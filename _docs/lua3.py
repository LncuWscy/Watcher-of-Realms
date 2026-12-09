import re
p = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
raw = open(p, 'rb').read()
dec = raw.translate(bytes(i ^ 42 for i in range(256)))
i = dec.find(b'BG_OneYearLoginLoading')
print(dec[max(0,i-900):i+900])