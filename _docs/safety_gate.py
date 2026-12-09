# -*- coding: utf-8 -*-
"""回灌安全闸：判断 1.6.54 的表行能否安全写进 1.6.39 的客户端。

判据：
  1) 去掉新端独有字段后，字段顺序必须与旧端完全一致；
  2) 共有字段类型必须一致；
  3) 主键个数与类型必须一致（否则字典项宽度变了）。
不满足的表整张跳过，交人工处理。
"""
import json, io, re, sys

def schema_of(dump_path):
    txt = io.open(dump_path, encoding='utf-8', errors='replace').read()
    fields, keys = {}, {}
    for m in re.finditer(r"public class CData_(\w+)_Element\b[^\n]*\n\{(.*?)\n\}", txt, re.S):
        fs = [(int(o, 16), t, n) for t, n, o in re.findall(
            r"^\tpublic ([A-Za-z0-9_\[\]<>\.]+) ([A-Za-z_]\w*); // (0x[0-9a-fA-F]+)$", m.group(2), re.M)]
        fs = [(o, t, n) for (o, t, n) in fs if o != 0x10]
        if fs:
            fields[m.group(1)] = sorted(fs)
    for a, t in re.findall(r"private bool _addItem\(([^)]*?),\s*CData_(\w+)_Element", txt):
        keys.setdefault(t, [(x.split()[0], x.split()[1]) for x in a.split(",")])
    return fields, keys

def check(of, nf, ok_, nk_):
    oi = {f[2]: f for f in of}
    trimmed = [f for f in nf if f[2] in oi]
    if [f[2] for f in trimmed] != [f[2] for f in of]:
        return False, '字段顺序不一致'
    for f in trimmed:
        if oi[f[2]][1] != f[1]:
            return False, '类型变更 %s: %s -> %s' % (f[2], oi[f[2]][1], f[1])
    if len(ok_) != len(nk_):
        return False, '主键个数 %d -> %d' % (len(ok_), len(nk_))
    for a, b in zip(ok_, nk_):
        if a[0] != b[0]:
            return False, '主键类型 %s -> %s' % (a[0], b[0])
    return True, ''

def run():
    old, oldk = schema_of(r'D:\Yx\WOR\WOR_Offline\il2cpp\out\dump.cs')
    new, newk = schema_of(r'D:\Yx\WOR\WOR_Offline\il2cpp154\dump.cs')
    safe, unsafe = [], []
    for t in sorted(set(old) & set(new)):
        ok, why = check(old[t], new[t], oldk.get(t, []), newk.get(t, []))
        (safe if ok else unsafe).append((t, why))
    json.dump({'safe': [t for t, _ in safe], 'unsafe': unsafe},
              io.open(r'D:\Yx\WOR\_docs\new154\safety.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    return safe, unsafe

if __name__ == '__main__':
    s, u = run()
    print('safe', len(s), 'unsafe', len(u))
    for t, w in u: print('  UNSAFE %-28s %s' % (t, w))
