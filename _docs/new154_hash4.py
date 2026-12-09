# -*- coding: utf-8 -*-
def net_string_hash(s):
    # .NET Framework / il2cpp 32-bit string.GetHashCode
    h1 = (5381 << 16) + 5381
    h2 = h1
    b = s.encode('utf-16-le')
    chars = [b[i] | (b[i+1] << 8) for i in range(0, len(b), 2)]
    i = 0
    n = len(chars)
    while n > 1:
        h1 = (((h1 << 5) + h1 + (h1 >> 27)) & 0xffffffff) ^ chars[i]
        h1 &= 0xffffffff
        h2 = (((h2 << 5) + h2 + (h2 >> 27)) & 0xffffffff) ^ chars[i+1]
        h2 &= 0xffffffff
        i += 2; n -= 2
    if n > 0:
        h1 = (((h1 << 5) + h1 + (h1 >> 27)) & 0xffffffff) ^ chars[i]
        h1 &= 0xffffffff
    return ((h1 + (h2 * 1566083941)) & 0xffffffff)

def to_signed(u):
    return u - 0x100000000 if u >= 0x80000000 else u

targets = {'Unit_m_mName_1000': 3843217805, 'Unit_m_mName_2377': None}
for s, t in targets.items():
    v = net_string_hash(s)
    print(s, 'net_hash', v, hex(v), 'signed', to_signed(v), '| target', t, 'MATCH' if t==v else '')
# also try lowercase / other formats
for s in ['unit_m_mname_1000','Unit_m_mName_1000 ','Unit_m_mName_1000\r\n']:
    print(repr(s), net_string_hash(s), hex(net_string_hash(s)))
