import sys, collections
p = r'D:\Yx\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
d = open(p,'rb').read()
print('size', len(d), 'magic', d[:4])
body = d[4:]
n = min(len(body), 300000)
# 找周期：对每个 lag 计算相等率（向量化用 bytes 比较）
best = []
for lag in range(1, 4097):
    a = body[4:4+ (n-lag)]
    b = body[4+lag:4+lag+len(a)]
    eq = sum(1 for x,y in zip(a,b) if x==y)
    rate = eq/len(a)
    best.append((rate, lag))
best.sort(reverse=True)
print('=== 顶层自相等率 Top 20 ===')
for r,l in best[:20]:
    print(f'  lag={l:6d} rate={r:.4%}')
