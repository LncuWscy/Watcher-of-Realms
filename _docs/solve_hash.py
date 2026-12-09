# -*- coding: utf-8 -*-
"""假设：哈希对字符是仿射的（h = K + Σ w_j·c_j，从末尾数第 j 位）。
   用 192 条已证实样本解线性方程组，反解出全部权重。"""
import json, io
M = 0xFFFFFFFF
pairs = json.load(io.open(r'D:\Yx\WOR\_docs\key_hash_pairs.json', encoding='utf-8'))
print('pairs', len(pairs))

MAXJ = 40
rows = []
for key, h in pairs:
    coeffs = [0] * (MAXJ + 1)   # 最后一列是常数 K
    L = len(key)
    for i, ch in enumerate(key):
        j = L - 1 - i
        if j >= MAXJ: continue
        coeffs[j] = (coeffs[j] + ord(ch)) & M
    coeffs[MAXJ] = 1
    rows.append((coeffs, h & M))

# 高斯消元 mod 2^32（2 不是素数，用奇主元 + 逐位消元较稳；这里先用整数 + 逆元，遇偶数主元换行）
def inv(a):
    # a 必须为奇数
    x = 1
    for _ in range(32):
        x = (x * (2 - a * x)) & M
    return x

n = len(rows)
piv = {}
r = 0
mat = [list(c) + [h] for c, h in rows]
for col in range(MAXJ + 1):
    pr = None
    for i in range(r, n):
        if mat[i][col] & 1:
            pr = i; break
    if pr is None:
        continue
    mat[r], mat[pr] = mat[pr], mat[r]
    iv = inv(mat[r][col])
    mat[r] = [(v * iv) & M for v in mat[r]]
    for i in range(n):
        if i != r and mat[i][col]:
            f = mat[i][col]
            mat[i] = [(a - f * b) & M for a, b in zip(mat[i], mat[r])]
    piv[col] = r
    r += 1
    if r == n: break
print('rank', r, 'of', MAXJ + 1)
sol = [0] * (MAXJ + 1)
for col, rr in piv.items():
    sol[col] = mat[rr][MAXJ + 1]
# 校验
ok = 0
for key, h in pairs:
    L = len(key); acc = sol[MAXJ]
    for i, ch in enumerate(key):
        j = L - 1 - i
        if j < MAXJ: acc = (acc + sol[j] * ord(ch)) & M
    if acc == h: ok += 1
print('verify %d/%d' % (ok, len(pairs)))
print('weights from end:', [(j, sol[j]) for j in range(12)])
print('K =', sol[MAXJ])
json.dump(sol, io.open(r'D:\Yx\WOR\_docs\hash_weights.json','w'))
