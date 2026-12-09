import collections
p = r'D:\Yx\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
d = open(p,'rb').read()[4:]
S = d[:3000000]
c = collections.Counter(S)
n = len(S)
print(f'样本 {n} 唯一字节值 {len(c)}')
print('=== 全部 256 值频率(仅列出 >0.05%) ===')
for b in range(256):
    f = c.get(b,0)/n
    if f > 0.0005:
        print(f'  0x{b:02X} ({b:3d}) {"%c" % b if 32<=b<127 else "  "}  {f:.4%}')
print()
# 按区段汇总
def rng(a,b): return sum(c.get(x,0) for x in range(a,b+1))/n
print(f'0x00-0x1F 控制: {rng(0,0x1f):.3%}')
print(f'0x20-0x3F 符号: {rng(0x20,0x3f):.3%}')
print(f'0x40-0x4F "@A-O" : {rng(0x40,0x4f):.3%}')
print(f'0x50-0x5F "P-_" : {rng(0x50,0x5f):.3%}')
print(f'0x60-0x6F "`a-o": {rng(0x60,0x6f):.3%}')
print(f'0x70-0x7F "p-~" : {rng(0x70,0x7f):.3%}')
print(f'0x80-0xFF 高字节: {rng(0x80,0xff):.3%}')
print(f'仅 0x41-0x5A (A-Z): {rng(0x41,0x5a):.3%}')
