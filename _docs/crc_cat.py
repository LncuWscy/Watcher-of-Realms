
# -*- coding: utf-8 -*-
PAIRS = [
 ('Skill_mBuffName_234899_3', 825700606),
 ('Skill_mBuffName_243501_2', 3735668461),
 ('Skill_mBuffName_5004119_1', 2450646081),
 ('Skill_mSkillName_3991894_1', 1355693380),
 ('Skill_mSkillSimpleDesc_228999_2', 2563513623),
 ('Skill_mSkillSimpleDesc_228999_3', 2563513624),
 ('Skin_mSourceDesc_19030000', 2870007203),
 ('Skin_mSourceDesc_19040000', 2870001691),
 ('Skin_mSourceDesc_19041000', 161321312),
 ('Skin_mSourceDesc_19051000', 161320290),
 ('Story_mHeroName_903600101_2', 1038779108),
]
M=0xFFFFFFFF
def crc_reflected(data, poly, init=0xFFFFFFFF, xorout=0xFFFFFFFF, refin=True):
    crc = init
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (poly if crc & 1 else 0)
    return crc ^ xorout
def crc_normal(data, poly, init=0xFFFFFFFF, xorout=0xFFFFFFFF):
    crc = init
    for b in data:
        crc ^= (b << 24)
        for _ in range(8):
            crc = ((crc << 1) ^ poly) & M if crc & 0x80000000 else (crc << 1) & M
    return crc ^ xorout
CAT = {
 'CRC32/ISO': ('r', 0xEDB88320),
 'CRC32/BZIP2': ('n', 0x04C11DB7),
 'CRC32/MPEG2': ('n', 0x04C11DB7),
 'CRC32/POSIX': ('n', 0x04C11DB7),
 'CRC32/JAMCRC': ('r', 0xEDB88320),
 'CRC32/XFER': ('n', 0x000000AF),
 'CRC32/C': ('r', 0x82F63B78),
 'CRC32/D': ('r', 0xD419CC15),
 'CRC32/Q': ('n', 0x814141AB),
 'CRC32/AIXM': ('n', 0x814141AB),
 'CRC32/AUTOSAR': ('n', 0xF4ACFB13),
 'CRC32/CDROM': ('n', 0x8001801B),
 'CRC32/ISCSI': ('r', 0xEDB88320),
}
VARIANTS = []
for init in (0xFFFFFFFF, 0, 0xFFFFFFFF^0xFFFFFFFF):
    for xorout in (0xFFFFFFFF, 0):
        VARIANTS.append((init, xorout))
ENCS = {
 'u8': lambda s: s.encode('utf-8'),
 'u8nul': lambda s: s.encode('utf-8')+b'\x00',
 'u16le': lambda s: s.encode('utf-16-le'),
 'u16lenul': lambda s: s.encode('utf-16-le')+b'\x00\x00',
 'u16be': lambda s: s.encode('utf-16-be'),
}
best=[]
for cname,(mode,poly) in CAT.items():
    for init,xorout in VARIANTS:
        for en,ef in ENCS.items():
            ok=0
            for s,v in PAIRS:
                d=ef(s)
                if mode=='r': h=crc_reflected(d,poly,init,xorout)
                else: h=crc_normal(d,poly,init,xorout)
                if h==v: ok+=1
            if ok: best.append((ok,cname,hex(init),hex(xorout),en))
best.sort(reverse=True)
print(best[:10] if best else "no CRC variant matched")
