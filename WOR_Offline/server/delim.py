# -*- coding: utf-8 -*-
"""WOR `$muf_table` 二进制表解析器 —— 直接读客户端安装包里的真实配置表。

【为什么这个模块是整轮的关键】
  阶段 463~467 的三处妥协（mAttr 手算 / 经验曲线近似 / 物品无名称图标）
  有一个共同前提：「CData_* 表在客户端安装包里没有数据」。
  这个前提是**错的**，错在两处：

    ① 表数据一直都在。它封在
         Watcher of Realms_Data\\StreamingAssets\\Document\\Document.unity3d
       这个 UnityFS bundle 里，675 个 TextAsset，每个以魔数 `$muf_table_1` 开头。
       阶段 466 只查了 BytesData/Bytes.bin（那里面是隐私政策 HTML），
       没查 Document.unity3d。

    ② 「表 0 行」是**探针调用错方法**造成的假象。
       阶段 467 的 lua_cfgavail467.lua 对所有表统一调 `GetValue_ByID`，
       但 431 个 CData 表里只有 135 个用这个名字。完整映射见 _docs/cdat_getters.json。

【线格式（675 张逐字节复验；已有 636/675 → 修正池读取后 675/675 自洽）】
   0x00 12B  magic "$muf_table_1"
   0x0C  1B  version = 0
   0x0D  4B  uint32 poolCount          字符串池**条数**（不是行数）
   0x11 池   poolCount 条，每条 [varint len][len 字节密文]
             密文解码：明文[i] = 密文[i] ^ (i & 0xFF)   （i = 条内下标，从 0 起）
             实测 Item 首条 len=09 密文 49 75 67 6e 5b 35 36 37 39 -> "Item_0001"
             实测 ItemQuality len(poolCount)=18，第 1 条 len=0（空串），
                  第 2 条 len=20 -> "common_tips_bg_rank1"
             ★ 长度是 **varint**（7 位一组、最高位继续）：ArmyShopItemRefresh
               第 1 条首字节 0xE0 0x01 -> len = 96+128 = 224（不是 224 单字节）
池后   1B  flags2
接着   4B  uint32 A = 行数（== 字典条目数，675/675 成立）
接着   4B  uint32 B = 该表"可序列化字段数"（见下方注意事项，不参与解码）
接着   4B  uint32 C = 字典区起点
数据区 [q, C)，q = 池尾 + 1(flags2) + 12(A/B/C)   ← 与字典首条 offset 恒等
   字典区 [C, EOF)：[uint32 dictByteSize][uint32 entryCount]
                     + entryCount × (uint32 主键, uint32 行绝对偏移)
   恒等式（675/675 成立）：C + 8 + dictByteSize == len(file)

【行布局（本模块核心结论）】
  字典条目 = 「主键值 → 该行在文件里的绝对偏移」，行按偏移升序，
  行长度 = 下一条偏移 − 本条偏移（最后一行到 C）→ **行长可变、由字典定界**。
  行内 = 除主键外的字段，按 dump.cs 字段 **偏移升序** 逐个编码；
  每个字段用哪个 reader 由 CData_X.ParseElement 的生成代码决定

  reader 字节语义（全部由 GameAssembly.dll 反汇编实证，地址为 RVA）：
    TableReader.ReadInt32      0x137E490  4B 小端（virtual，故反汇编里是 call [vtbl+0x170]）
    TableReader.ReadInt16      0x137E560  2B
    TableReader.ReadSingle     0x137E5D0  4B float
    TableReader.ReadDouble     0x137E6B0  8B
    TableReader.ReadByte       0x137E8A0  1B
    TableReader.ReadBoolean    0x137E8E0  1B
    TableReader.ReadString     0x137E930  varint(len) + len 字节 ^(条内下标)
                                          ★ 675 张表一次都没用到（无内联字符串）
    TableReader.ReadPoolString 0x137DF70  4B 池下标（0 基，越界返回 null）
                                          = ReadInt32() 然后 strings[idx]
    TableReader.ReadIntArray   0x137D550  1B count + count×int32
    TableReader.ReadIntArray2  0x137D9B0  1B n + n×(1B m + m×int32)
    TableReader.ReadFloatArray 0x137D680  1B count + count×float
    TableReader.ReadFloatArray2 0x137D7B0 同 IntArray2 结构
    TableReader.ReadPoolStringArray  0x137E040  1B count + count×uint32 池下标
    TableReader.ReadPoolStringArray2 0x137E250  1B n + n×(1B m + m×uint32)
    TableReader.ReadStringArray/ReadStringArray2  0x137DBB0/0x137DD70  同构，但未使用

  ★ 关键：**`m_m` 前缀的 string 字段不占行内空间**
    这类字段由生成代码用 LanguageMgr$$GetLanguageValue 现场查多语言，不落盘。
    验证方式：587 张表的 ParseElement 反汇编 + 读调用序列比对，
    560 张可比对的表 **零偏差**，另 27 张差异全部由「主键含 string」解释
    （_addItem 签名统计：int 409、int,int 150、string 21、int+string 5、string+string 1、uint 1
     = 587，正好覆盖 27 张异常表）。
    实例：ItemQuality m_mQualityName(0x18)/m_mEquipNamePrefix(0x40) 不落盘，
          m_IconEffect(0x20)/m_QualityFlag(0x28)/m_QualityEffect(0x30)/
          m_BattleQualityEffect(0x38) 是池下标 → 行 16B = 4×uint32
          （反汇编 0x171AA30 起：GetLanguageValue 存 [+0x18]，
           0x171AD73/ADD9/AE49/AEB6 四次 ReadPoolString 分别存 [+0x20][+0x28][+0x30][+0x38]）

【字段来源】
  · 优先 _docs/cdat_fields.json（30 张表，已抽好）；
  · 其余从 D:\\WOR_Offline\\il2cpp\\out\\dump.cs 现抽（
      `public class CData_X_Element { ... public int m_Foo; // 0x14 ... }`），
    主键名从 `private bool _addItem(int <Key>, CData_X_Element ...)` 取；
    主键**个数**还可由字典条目大小反推：nkeys = dictEntrySize/4 − 1
    （HeroLevel 8B/条 → 1 键；ActivityDecryption 12B/条 → MapId+Id 双键）。

【为什么仍保留「试解 + 自证」】
  字节层只约束长度，不约束语义：同一段字节可能有多种等价切法
  （例如某行 16B 既可以是 [池串,池串,池串,池串]，也可以在开头跳一个字段）。
  因此本模块的每一行解码都要求 **所有行都精确落在字典给出的边界上**，
  全表通过才输出 rows，否则 rows 为空并给出 reason（不猜、不留假象）。

用法：
    from delim import load_bundle, parse_table, decode_rows, load_table
    t = parse_table(raw_bytes, name="HeroLevel")   # 容器层 + 行层
    t["rows"]                                      # [{字段名: 值}, ...]
    decode_rows(raw_bytes, "HeroLevel")            # 只取行
    list_tables(bundle_path)                       # 675 张表名
自检：python delim.py   （容器层 + 行层，均有外部真值可核对）
"""
import io
import json
import os
import re
import struct
import sys

sys.stdout.reconfigure(encoding="utf-8")

MAGIC = b"$muf_table_1"
POOL_AT = 17                                     # 0x11：池/标志字节起点
HDR = POOL_AT                                    # 兼容旧名（旧代码里 HDR=18 是错的）
HDREND_AFTER_POOL = 1 + 4 + 4 + 4                # flags2 + A + B + C = 13

# 【阶段507 ★ 路径推导】这里原来写死 `D:\WOR_Offline\...`
#   （阶段480 时代的工程位置）。工程搬到 `D:\Yx\WOR\WOR_Offline` 之后，
#   `DUMP_CS` 指向一个**不存在的文件**，于是 `extract_dump()` 抽不到字段表，
#   凡是 `cdat_fields.json` 里没有的表（SkillLevelUp / HeroAdvanced / Awakening…）
#   全部报「解出 0 行」—— 而它们的 .bytes 文件其实是好的。
#   后果不是崩，是**静默降级**：hero_cfg 拿不到技能表 ⇒ 养成面板没技能行。
#   改成按本文件位置推导，搬到哪儿都成立；环境变量仍可覆盖（便携包/他人机器）。
_HERE_ = os.path.dirname(os.path.abspath(__file__))
_ROOT_ = os.path.dirname(os.path.dirname(_HERE_))     # ...\Yx\WOR
BUNDLE = os.environ.get("WOR_BUNDLE") or (
    os.path.join(_ROOT_, "Watcher of Realms_Data", "StreamingAssets",
                 "Document", "Document.unity3d"))
DOCS = os.environ.get("WOR_DOCS") or os.path.join(_ROOT_, "_docs")
CACHE = os.path.join(DOCS, "muf")                # 675 个 .bytes 的落地目录
FIELDS_JSON = os.path.join(DOCS, "cdat_fields.json")
DUMP_CS = os.environ.get("WOR_DUMP_CS") or os.path.join(
    _HERE_, "..", "il2cpp", "out", "dump.cs")
DUMP_CS = os.path.abspath(DUMP_CS)
CFG469 = os.environ.get("WOR_CFG469") or os.path.join(_HERE_, "cfg469.json")


# ---------------------------------------------------------------- 字符串
def unx(buf, start=0):
    """把一段 `字节 ^ (位置 & 0xFF)` 解回明文。

    key 就是**段内从 0 起的字符下标**，不是全局文件偏移、也不加 1。
    逐字符实证（Item 表第一串）：
        密文 49 75 67 6e 5b 35 36 37 39
        下标 00 01 02 03 04 05 06 07 08
        明文 49 74 65 6d 5f 30 30 30 31   = "Item_0001"
    反汇编佐证：ReadString 0x137E930 的拷贝循环里
        `movzx ecx, bl / sub cl, r10b / xor cl, byte ptr [rax + r8 + 0x20]`
    其中 r10b = 该串起点、bl = 当前下标 → 异或键 = 条内下标。
    """
    return bytes((c ^ ((i + start) & 0xFF)) & 0xFF
                 for i, c in enumerate(buf))


def rdvar(b, i):
    """varint（7 位一组、小端、最高位继续）→ (value, next_index)。"""
    val = 0
    shift = 0
    n = len(b)
    while i < n:
        c = b[i]
        i += 1
        val |= (c & 0x7F) << shift
        shift += 7
        if c < 0x80:
            break
        if shift > 63:
            break
    return val, i


def read_pool(b, q=POOL_AT, count=None):
    """读字符串池。返回 (list[str], 池后偏移)。

    count 由文件头 0x0D 给出（**不是**启发式终止）。
    逐条 [varint len][len 字节 ^下标]。UTF-8 容错解（errors="replace"）：
    CommonConfig / CommonCrossConfig / UnionConfig 三张表的池里确有非法 UTF-8 字节，
    但长度结构完全自洽，不能因此截断。
    """
    out = []
    n = len(b)
    if count is None:
        count = struct.unpack_from("<I", b, 13)[0]
    for _ in range(count):
        if q >= n:
            break
        L, q2 = rdvar(b, q)
        if q2 + L > n:
            break
        out.append(unx(b[q2:q2 + L]).decode("utf-8", "replace"))
        q = q2 + L
    return out, q


# ---------------------------------------------------------------- 数值层
def _u32(b, i):
    if i + 4 > len(b):
        return None, i
    return struct.unpack_from("<I", b, i)[0], i + 4


def _i32(b, i):
    if i + 4 > len(b):
        return None, i
    return struct.unpack_from("<i", b, i)[0], i + 4


# ---------------------------------------------------------------- 字段类型
# C# 标量 → (struct 格式, 字节数)
SCALAR = {
    "int": ("<i", 4), "uint": ("<I", 4), "float": ("<f", 4),
    "short": ("<h", 2), "ushort": ("<H", 2), "byte": ("<B", 1),
    "sbyte": ("<b", 1), "bool": ("<B", 1), "long": ("<q", 8),
    "ulong": ("<Q", 8), "double": ("<d", 8),
}
ARRAY_ELEM = {"int[]": "int", "uint[]": "uint", "float[]": "float",
              "int[][]": "int", "uint[][]": "uint", "float[][]": "float"}
MAXCNT = 4096          # 数组计数只挡明显越界；正确性由「整行精确落到字典边界」保证
STR_TYPES = ("string", "string[]", "string[][]")
KIND_STR = {"string": "poolstr", "string[]": "pstrarr", "string[][]": "pstrarr2"}


def build_schema(fields, nkeys=1):
    """把 [(offset, type, name)] 变成行内字段序列 [(offset, type, name, kind, sub)]。

    规则（有反汇编级证据，见模块头）：
      · 0x10 = 基类 m_bError，从不落盘；
      · 前 nkeys 个字段 = 主键，值来自字典，不占行内空间；
      · `m_m` 开头的 string/string[]/string[][] = 多语言现场查，不落盘（skip）；
      · 其余 string 家族 = 池下标；
      · 其余按类型定长 / 数组结构。
    """
    body = []
    real = [(o, t, n) for (o, t, n) in fields if o != 0x10]
    for i, (off, ty, nm) in enumerate(real):
        if i < nkeys:                      # 主键：值来自字典，不占行内空间
            continue
        if ty in STR_TYPES:
            kind = "skip" if nm.startswith("m_m") else KIND_STR[ty]
            body.append((off, ty, nm, kind, None))
        elif ty in SCALAR:
            body.append((off, ty, nm, "scalar", ty))
        elif ty in ARRAY_ELEM:
            elem = ARRAY_ELEM[ty]
            kind = "arr2" if ty.endswith("[][]") else "arr"
            body.append((off, ty, nm, kind, elem))
        else:
            body.append((off, ty, nm, "unknown", ty))
    body.sort()
    return body


# ---------------------------------------------------------------- 行层读取
def _read_value(b, p, end, kind, sub, pool):
    """按 kind 解一个字段值。返回 (值, 新位置)；越界/非法返回 (None, None)。"""
    npool = len(pool)
    if kind == "skip":
        return None, p
    if kind == "scalar":
        fmt, sz = SCALAR[sub]
        if p + sz > end:
            return None, None
        return struct.unpack_from(fmt, b, p)[0], p + sz
    if kind == "poolstr":
        if p + 4 > end:
            return None, None
        i = struct.unpack_from("<I", b, p)[0]
        return (pool[i] if i < npool else None), p + 4
    if kind in ("arr", "arr2"):
        fmt, sz = SCALAR[sub]
        if p >= end:
            return None, None
        n = b[p]
        p += 1
        if n > MAXCNT:
            return None, None
        out = []
        if kind == "arr":
            if p + n * sz > end:
                return None, None
            for _ in range(n):
                out.append(struct.unpack_from(fmt, b, p)[0])
                p += sz
            return out, p
        for _ in range(n):
            if p >= end:
                return None, None
            m = b[p]
            p += 1
            if m > MAXCNT or p + m * sz > end:
                return None, None
            inner = []
            for _ in range(m):
                inner.append(struct.unpack_from(fmt, b, p)[0])
                p += sz
            out.append(inner)
        return out, p
    if kind in ("pstrarr", "pstrarr2"):
        if p >= end:
            return None, None
        n = b[p]
        p += 1
        if n > MAXCNT:
            return None, None
        out = []
        if kind == "pstrarr":
            if p + n * 4 > end:
                return None, None
            for _ in range(n):
                i = struct.unpack_from("<I", b, p)[0]
                p += 4
                out.append(pool[i] if i < npool else None)
            return out, p
        for _ in range(n):
            if p >= end:
                return None, None
            m = b[p]
            p += 1
            if m > MAXCNT or p + m * 4 > end:
                return None, None
            inner = []
            for _ in range(m):
                i = struct.unpack_from("<I", b, p)[0]
                p += 4
                inner.append(pool[i] if i < npool else None)
            out.append(inner)
        return out, p
    return None, None


def _walk(b, p, end, kind, sub, pool):
    """只算位置、不建值（校验用，比 _read_value 便宜）。"""
    _, p2 = None, None
    if kind in ("poolstr",):
        if p + 4 > end:
            return None
        return p + 4
    if kind == "scalar":
        p += SCALAR[sub][1]
        return p if p <= end else None
    if kind == "skip":
        return p
    # 数组类：结构已知，走 _read_value 的真值路径以确保计数合法
    _, p2 = _read_value(b, p, end, kind, sub, pool)
    return p2


def _decode_rows(b, schema, rows, pool, keys):
    """rows = [(start, end, [keyvals...])]；任一失败返回 (None, 失败原因)。

    行尾截断：写表工具**不写行尾的默认值字段**（Nationality 行长在 32/40 之间交替，
    差值正是末尾 (m_BattleServer, m_TestBattleServer) = (0,0) 被省掉；
    AccessSource 全部字段为默认 → 整行 0 字节）。因此这里允许「读到行尾即停」，
    未出现的尾字段填默认值（标量 0 / 字符串与数组 None），但**不允许越界**。
    """
    out = []
    for start, end, kvals in rows:
        p = start
        rec = {}
        for (off, ty, nm, kind, sub) in schema:
            if p == end:
                rec[nm] = _default(kind, sub)
                continue
            v, p = _read_value(b, p, end, kind, sub, pool)
            if p is None:
                return None, "行@%d 字段 %s(%s) 越界/非法" % (start, nm, kind)
            rec[nm] = v
        if p != end:
            return None, "行@%d 解到 %d，应为 %d（差 %d 字节）" % (start, p, end, end - p)
        for i, kn in enumerate(keys):
            rec[kn] = kvals[i] if i < len(kvals) else None
        out.append(rec)
    return out, ""


def _default(kind, sub):
    """行尾截断后未出现的字段 = C# 默认值。"""
    if kind == "scalar":
        return 0.0 if sub in ("float", "double") else 0
    if kind in ("arr", "arr2", "pstrarr", "pstrarr2"):
        return None
    return None


# ---------------------------------------------------------------- 字段来源
_FIELD_CACHE = {}
_DUMP_CACHE = {}


def load_fields(path=None):
    """{表名: [(offset, type, fieldname), ...]}（按 offset 升序）——cdat_fields.json。"""
    p = path or FIELDS_JSON
    if not os.path.exists(p):
        return {}
    raw = json.load(io.open(p, encoding="utf-8"))
    out = {}
    for t, flds in (raw or {}).items():
        rows = [(int(f["offset"]), f["type"], f["name"]) for f in flds]
        rows.sort()
        out[t] = rows
    return out


def extract_dump(path=None):
    """从 dump.cs 抽 {表: [(off,type,name)]} 与 {表: [主键名, ...]}（带缓存）。

    dump.cs 是 Il2CppDumper 产物，字段行形如
        `\tpublic int m_QualityId; // 0x14`
    主键来自 `private bool _addItem(int <Key>, CData_X_Element element)`。
    """
    p = path or DUMP_CS
    if p in _DUMP_CACHE:
        return _DUMP_CACHE[p]
    res = {"fields": {}, "keys": {}}
    if not os.path.exists(p):
        _DUMP_CACHE[p] = res
        return res
    txt = io.open(p, encoding="utf-8", errors="replace").read()
    for m in re.finditer(r"public class CData_(\w+)_Element\b[^\n]*\n\{(.*?)\n\}",
                         txt, re.S):
        fs = [(int(o, 16), t, n) for t, n, o in re.findall(
            r"^\tpublic ([A-Za-z0-9_\[\]<>\.]+) ([A-Za-z_]\w*); // (0x[0-9a-fA-F]+)$",
            m.group(2), re.M)]
        if fs:
            res["fields"][m.group(1)] = sorted(fs)
    for a, t in re.findall(r"private bool _addItem\(([^)]*?),\s*CData_(\w+)_Element",
                           txt):
        res["keys"].setdefault(t, [x.split()[1] for x in a.split(",")])
    _DUMP_CACHE[p] = res
    return res


def fields_for(table, fields=None, cdat=None, dump=None):
    """(字段表, 主键名表)。fields 显式给出时优先，否则查 cdat_fields.json / dump.cs。"""
    if fields:
        fs = [(int(f[0]), f[1], f[2]) for f in fields] if not isinstance(
            fields[0], dict) else [(int(f["offset"]), f["type"], f["name"])
                                   for f in fields]
        return sorted(fs), None
    cdat = load_fields() if cdat is None else cdat
    if table in cdat:
        return cdat[table], None
    d = extract_dump() if dump is None else dump
    return d["fields"].get(table), d["keys"].get(table)


# ---------------------------------------------------------------- 字典区
def _dict_ok(ents, C, dstart):
    if not ents:
        return False
    offs = [e[1] for e in ents]
    if offs != sorted(offs):
        return False
    if offs[0] < dstart or offs[-1] > C:
        return False
    return True


def _dict_fixed(b, C, dbs, ec, nkeys):
    """定长字典项：[u32 主键 × nkeys][u32 行偏移]（HeroLevel / ItemQuality / Chapter…）。"""
    per = dbs // ec
    if per % 4 or nkeys < 1 or per // 4 != nkeys + 1:
        return None
    try:
        ents = []
        for i in range(ec):
            vals = struct.unpack_from("<%dI" % (per // 4), b, C + 8 + per * i)
            ents.append((list(vals[:nkeys]), vals[nkeys]))
    except struct.error:
        return None
    return ents if _dict_ok(ents, C, 0) else None


def _dict_varlen(b, C, dbs, ec, key_types):
    """变长字典项：每个主键按类型读（string = [varint len][len 字节 ^ 条内下标]，
    数值 = u32），最后跟 u32 行偏移。

    实证 CommonConfig（_addItem(string Config)）：dbs=17950 ec=718
      [16]"CostRecoverSpeed"+34229、[22]"ShowPathWarningAdvTime"+34233 …
      按此结构读满 718 条后 q 正好落在 C+8+dbs，且偏移严格升序。
    BlackMarket（int ID + string RandomGroup）同理，per=54.58 非整 → 定长读法必错。
    """
    n = len(b)
    q = C + 8
    end = C + 8 + dbs
    out = []
    try:
        for _ in range(ec):
            keys = []
            for ty in key_types:
                if ty == "string":
                    L, q2 = rdvar(b, q)
                    if q2 + L > n:
                        return None
                    keys.append(unx(b[q2:q2 + L]).decode("utf-8", "replace"))
                    q = q2 + L
                else:
                    keys.append(struct.unpack_from("<I", b, q)[0])
                    q += 4
            off = struct.unpack_from("<I", b, q)[0]
            q += 4
            if q > end:
                return None
            out.append((keys, off))
    except struct.error:
        return None
    if q != end:                     # 强校验：必须正好读完整个字典区
        return None
    return out if _dict_ok(out, C, 0) else None


# ---------------------------------------------------------------- 容器层
def parse_table(b, name=None, fields=None, decode=True, want_header_scan=False):
    """解析一个 `$muf_table_1` 文件。

    返回 dict：
      name        表名
      version     u8  @0x0C
      count       u32 @0x0D   = poolCount（字符串池条数）
      pool        list[str]   字符串池
      pool_end    池后绝对偏移
      flags2      u8  池后的标志字节
      row_count   u32 A      声明行数（== 字典条目数）
      field_count u32 B
      dict_off    u32 C      字典区起点
      data_start  q          数据区起点（= 字典首条 offset）
      dict        [{key:[...], off:int, end:int}]   字典（行边界）
      schema      [{offset,type,name,kind,sub}]     行内布局（解出时才有）
      rows        [{字段名: 值}, ...]
      reason      为什么 rows 为空（诚实标注）
      raw_len / layout
    """
    d = {"version": None, "count": None, "mark": None, "flags2": None,
         "pool": [], "pool_end": None, "row_count": None, "field_count": None,
         "dict_off": None, "data_start": None, "dict": [], "schema": None,
         "rows": [], "reason": "", "raw_len": len(b), "layout": {},
         "name": name, "sections": []}
    if len(b) < HDR + 1 or b[:12] != MAGIC:
        d["reason"] = "magic 不是 $muf_table_1"
        return d

    d["version"] = b[12]
    d["count"] = struct.unpack_from("<I", b, 13)[0]
    d["mark"] = b[POOL_AT]                      # 兼容旧字段名（= 池首字节或 flags2）
    pool, q = read_pool(b, POOL_AT, d["count"])
    d["pool"], d["pool_end"] = pool, q
    if q + HDREND_AFTER_POOL > len(b):
        d["reason"] = "池越界"
        return d
    d["flags2"] = b[q]
    A, B, C = struct.unpack_from("<III", b, q + 1)
    d["row_count"], d["field_count"], d["dict_off"] = A, B, C
    d["data_start"] = q + HDREND_AFTER_POOL
    # flags2 & 4：字典起点前多一个 int32（675 张里只有 AllLanguageTemplete 命中）
    extra = 0
    if d["flags2"] & 4 and d["data_start"] + 12 + 4 <= len(b):
        cand = struct.unpack_from("<I", b, q + 1 + 12)[0]
        if not (C + 8 <= len(b) and struct.unpack_from("<I", b, C)[0] + 8 + C == len(b)):
            if cand + 8 <= len(b) and struct.unpack_from("<I", b, cand)[0] + 8 + cand == len(b):
                extra = 4
                d["dict_off"] = cand
                d["data_start"] = q + HDREND_AFTER_POOL + 4
                C = cand
    d["extra_u32"] = extra

    ok_len = (C + 8 <= len(b))
    dbs = ec = 0
    d["layout"] = {"header_ok": True, "pool_terminated": q < len(b),
                   "dict_in_file": ok_len, "dict_self_consistent": False,
                   "data_start_le_dict": d["data_start"] <= C}
    if not ok_len:
        d["reason"] = "字典区越界（C=%d > len=%d）" % (C, len(b))
        return d
    dbs, ec = struct.unpack_from("<II", b, C)
    d["layout"]["dict_self_consistent"] = (C + 8 + dbs == len(b))
    d["layout"]["rowcount_eq_entrycount"] = (A == ec)
    if not d["layout"]["dict_self_consistent"]:
        d["reason"] = ("字典区不自洽：C+8+dictByteSize=%d != len=%d"
                       % (C + 8 + dbs, len(b)))
        return d
    if ec == 0 or dbs == 0:
        d["reason"] = "字典条目数为 0（dbs=%d ec=%d）" % (dbs, ec)
        return d

    # 字段名/主键名要先定：主键类型决定字典项是定长还是变长
    fs, knames = fields_for(name, fields) if name else (None, None)
    hint = None
    if knames and fs:
        hint = []
        for k in knames:
            ty = None
            for f in fs:
                if f[2].lower() in ("m_" + k.lower(), k.lower()):
                    ty = f[1]
                    break
            hint.append(ty or "int")
    per = dbs // ec if dbs % ec == 0 else 0
    nkey_fixed = (per // 4 - 1) if (per >= 8 and per % 4 == 0) else None
    modes = (["varlen", "fixed"]
             if (hint and any(t == "string" for t in hint)) else ["fixed", "varlen"])
    ents = None
    mode = None
    nkeys = None
    if hint:
        for m in modes:
            if m == "fixed" and nkey_fixed:
                e = _dict_fixed(b, C, dbs, ec, nkey_fixed)
                if e is not None:
                    ents, mode, nkeys = e, "fixed", nkey_fixed
                    key_types = [t if t in SCALAR or t == "string" else "int"
                                 for t in hint]
                    break
            elif m == "varlen":
                key_types = [t if t == "string" else "int" for t in hint]
                e = _dict_varlen(b, C, dbs, ec, key_types)
                if e is not None:
                    ents, mode, nkeys = e, "varlen", len(key_types)
                    break
    else:
        # 无主键名：定长先试，失败再按「主键类型组合」小范围猜变长（只为了拿到行边界）
        if nkey_fixed:
            e = _dict_fixed(b, C, dbs, ec, nkey_fixed)
            if e is not None:
                ents, mode, nkeys = e, "fixed", nkey_fixed
                key_types = [(fs[i][1] if fs and i < len(fs) else "int")
                             for i in range(nkeys)]
        if ents is None:
            for kt in (["int"], ["string"], ["int", "string"],
                       ["string", "string"], ["int", "int"]):
                e = _dict_varlen(b, C, dbs, ec, kt)
                if e is not None:
                    ents, mode, nkeys, key_types = e, "varlen", len(kt), list(kt)
                    break
    if ents is None:
        d["reason"] = ("字典区结构未定（dbs=%d ec=%d per=%s；"
                       "定长与变长两种读法都不自洽）" % (dbs, ec, per or "-"))
        return d
    d["dict_mode"] = mode
    if not knames or len(knames) != nkeys:
        knames = [(fs[i][2] if fs and i < len(fs) else "key%d" % (i + 1))
                  for i in range(nkeys)]
    if mode == "fixed":
        # 定长读法里 string 主键存的是池下标
        for e in ents:
            for i in range(nkeys):
                if key_types[i] == "string":
                    idx = e[0][i]
                    e[0][i] = pool[idx] if idx < len(pool) else None
    ents.sort(key=lambda e: e[1])
    d["dict"] = [{"key": e[0], "off": e[1],
                  "end": (ents[i + 1][1] if i + 1 < len(ents) else C)}
                 for i, e in enumerate(ents)]
    d["dict_key_types"] = key_types
    if want_header_scan:
        d["sections"] = _scan_sections(b, q + HDREND_AFTER_POOL, A)


    if not decode:
        return d
    if fs is None:
        d["reason"] = ("无字段表（%s 不在 cdat_fields.json 且 dump.cs 不可用），"
                       "只解到字典层" % (name or "?"))
        return d
    schema = build_schema(fs, nkeys)
    if ec != A:
        d["reason"] = "行数 A=%d 与字典条目数 %d 不等，行边界不可信" % (A, ec)
        return d
    if all(r["end"] == r["off"] for r in d["dict"]):
        # 数据区为空：所有行都只存了主键（AccessSource 就是这种）
        rows = []
        for r in d["dict"]:
            rec = {nm: None for (off, ty, nm, kind, sub) in schema}
            for i, kn in enumerate(knames):
                rec[kn] = r["key"][i]
            rows.append(rec)
        d["schema"] = [{"offset": o, "type": t, "name": n, "kind": k,
                        "sub": s} for (o, t, n, k, s) in schema]
        d["rows"] = rows
        d["reason"] = "数据区为空（行长 0）：所有行只存主键"
        return d
    bad = [x for x in schema if x[3] == "unknown"]
    if bad:
        d["reason"] = "字段类型未识别：%s" % [x[2] for x in bad][:4]
        return d
    rows = [(r["off"], r["end"], r["key"]) for r in d["dict"]]
    out, why = _decode_rows(b, schema, rows, pool, knames)
    d["schema"] = [{"offset": o, "type": t, "name": n, "kind": k, "sub": s}
                   for (o, t, n, k, s) in schema]
    if out is None:
        d["reason"] = "行布局校验失败：" + why
        return d
    d["rows"] = out
    return d


def _scan_sections(b, q, count):
    """枚举候选段（历史遗留 API；线格式已定，正常解析不再依赖它）。"""
    out = []
    n = len(b)
    i = q
    while i + 5 <= n and len(out) < 256:
        first, _ = _u32(b, i + 4)
        out.append({"at": i, "type": b[i], "first_u32": first})
        i += 1
    return out


# ---------------------------------------------------------------- 行层 API
def decode_rows(raw_bytes, table_name, fields=None):
    """把一张表的行解成 [{字段名: 值}, ...]（解不开返回 []）。

    raw_bytes  = 整个 `.bytes` 文件内容（含魔数与字典）
    table_name = 表名（用来查字段表）
    fields     = 可选，[(offset, type, name)] 或 cdat_fields.json 的 dict 列表
    """
    d = parse_table(raw_bytes, name=table_name, fields=fields, decode=True)
    return d.get("rows") or []


def load_table(table_name, cache=None, fields=None):
    """按表名读 `.bytes` 并解析（返回 parse_table 的 dict）。"""
    p = os.path.join(cache or CACHE, table_name + ".bytes")
    if cache is None and fields is None and os.environ.get("WOR_CONTENT_PROFILE"):
        import content_profile
        adapted = content_profile.load_table(table_name, p)
        if adapted is not None:
            return adapted
    with open(p, "rb") as fh:
        return parse_table(fh.read(), name=table_name, fields=fields)


# ---------------------------------------------------------------- bundle
def list_tables(path=None):
    """列出 bundle 里全部表名（不解析内容）。"""
    import UnityPy
    UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
    env = UnityPy.load(path or BUNDLE)
    out = []
    for o in env.objects:
        if o.type.name != "TextAsset":
            continue
        d = o.read()
        out.append(str(getattr(d, "m_Name", "") or ""))
    return sorted(out)


def load_bundle(path=None, outdir=None):
    """把 bundle 里 675 个表落成 .bytes，返回 {表名: 路径}。"""
    import UnityPy
    UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
    outdir = outdir or CACHE
    os.makedirs(outdir, exist_ok=True)
    env = UnityPy.load(path or BUNDLE)
    out = {}
    for o in env.objects:
        if o.type.name != "TextAsset":
            continue
        d = o.read()
        nm = str(getattr(d, "m_Name", "") or "")
        sc = getattr(d, "m_Script", None)
        raw = (sc.encode("utf-8", "surrogateescape")
               if isinstance(sc, str) else bytes(sc))
        p = os.path.join(outdir, nm + ".bytes")
        with open(p, "wb") as fh:
            fh.write(raw)
        out[nm] = p
    return out


def table_path(name, cache=None):
    return os.path.join(cache or CACHE, name + ".bytes")


def _cache_files(cache=None):
    c = cache or CACHE
    if not os.path.isdir(c):
        return []
    return sorted(f for f in os.listdir(c) if f.endswith(".bytes"))


# ---------------------------------------------------------------- 自检
def _selftest():
    """容器层自检。全部对着真实字节，不依赖任何常量表。"""
    fails = []
    files = _cache_files()
    print("① 缓存表数量: %d  (%s)" % (len(files), CACHE))
    if len(files) < 600:
        fails.append("缓存表太少(%d)，先跑 load_bundle()" % len(files))

    print()
    print("② 675/675 头部自洽（magic / version=0 / poolCount 可读）+ 字典恒等式")
    bad = 0
    total_rows = 0
    noid = 0
    for f in files:
        b = open(os.path.join(CACHE, f), "rb").read()
        if len(b) < HDR + 1 or b[:12] != MAGIC:
            bad += 1
            continue
        d = parse_table(b, decode=False)
        total_rows += d["row_count"] or 0
        if not d["layout"].get("dict_self_consistent"):
            noid += 1
    print("   坏头 %d / 字典恒等式失败 %d / 总行数 %d" % (bad, noid, total_rows))
    if bad:
        fails.append("%d 张表头坏了" % bad)
    if noid:
        fails.append("%d 张表 C+8+dictByteSize != len" % noid)

    print()
    print("③ 字符串池按 poolCount 逐条可解（ItemQuality 已知 18 条，首条为空串）")
    p = os.path.join(CACHE, "ItemQuality.bytes")
    if os.path.exists(p):
        d = parse_table(open(p, "rb").read(), decode=False)
        print("    poolCount=%d pool=%d flags2=%d"
              % (d["count"], len(d["pool"]), d["flags2"]))
        for s in d["pool"][:5]:
            print("     %r" % s)
        if len(d["pool"]) != d["count"]:
            fails.append("ItemQuality 池条数与 poolCount 不符")
        if d["pool"][:2] != ["", "common_tips_bg_rank1"]:
            fails.append("ItemQuality 池前两条解错")

    print()
    print("④ varint 池长度（ArmyShopItemRefresh 首条 len=224 = 0xE0 0x01）")
    p = os.path.join(CACHE, "ArmyShopItemRefresh.bytes")
    if os.path.exists(p):
        d = parse_table(open(p, "rb").read(), decode=False)
        L0, q0 = rdvar(open(p, "rb").read(), POOL_AT)
        print("    首条 len=%d, count=%d, pool=%d" % (L0, d["count"], len(d["pool"])))
        if L0 != 224 or d["count"] != 1:
            fails.append("ArmyShopItemRefresh 首条 varint 长度应为 224")

    print()
    print("⑤ poolCount 驱动的池读取：len(pool)==poolCount，且无池表确实为空")
    nz = 0
    for f in files:
        b = open(os.path.join(CACHE, f), "rb").read()
        d = parse_table(b, decode=False)
        if d["count"] is None:
            continue
        if len(d["pool"]) != d["count"]:
            nz += 1
    print("   pool 条数 != poolCount 的表：%d" % nz)
    if nz:
        fails.append("%d 张表池条数与 poolCount 不符" % nz)
    for nm in ("AccessSource", "BattleStageRule", "HeroLevel", "ShopType"):
        p = os.path.join(CACHE, nm + ".bytes")
        if not os.path.exists(p):
            continue
        d = parse_table(open(p, "rb").read(), decode=False)
        print("   %-18s count=%-4d pool=%-3d flags2=%-3d rows=%d"
              % (nm, d["count"], len(d["pool"]), d["flags2"], d["row_count"]))
        if d["count"] == 0 and d["pool"]:
            fails.append("%s poolCount=0 却解出字符串" % nm)

    print()
    print("⑥ 关键表全部在包里")
    want = ["Stage", "StageWave", "StageStarConditions", "Chapter", "Item",
            "ItemQuality", "EquipBase", "Artifact", "Shop", "Lottery",
            "LotteryRate", "UpStar", "Quest", "Unit", "HeroLevel",
            "Attribute", "Skin", "BMCommodity", "DropGroup",
            "AllLanguageTemplete", "UILanguage", "MultiLanguage",
            "InitLangTxt"]
    names = [os.path.splitext(f)[0] for f in files]
    for w in want:
        hit = w in names
        print("   [%s] %s" % ("OK" if hit else "!!", w))
        if not hit:
            fails.append("缺表 %s" % w)

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


def _selftest_rows():
    """行层自检：判据全部是**外部可核对的语义**（cfg469.json 运行时真值 / 目录常量）。"""
    fails = []
    print("⑦ 行层：HeroLevel 60 行，与 cfg469.json 五个点逐值相等")
    truth = {}
    if os.path.exists(CFG469):
        cfg = json.load(io.open(CFG469, encoding="utf-8"))["tables"]
        truth = {k: v["rows"] for k, v in cfg.items()}
    else:
        print("   !! 缺 %s，跳过真值对拍" % CFG469)
        fails.append("缺 cfg469.json")
    p = os.path.join(CACHE, "HeroLevel.bytes")
    if os.path.exists(p):
        d = load_table("HeroLevel")
        rows = d["rows"]
        print("   行数=%d（字典条目 %d）  schema=%s"
              % (len(rows), len(d["dict"]),
                 [(f["name"], f["kind"]) for f in (d["schema"] or [])]))
        if len(rows) != 60:
            fails.append("HeroLevel 应 60 行，实为 %d（%s）" % (len(rows), d["reason"]))
        tmap = {r[0]: r for r in truth.get("HeroLevel", [])}
        for lv in (1, 2, 3, 10, 50):
            got = next((r for r in rows if r.get("m_HeroLevel") == lv), None)
            exp = tmap.get(lv)
            if exp is None:
                continue
            want_ = {"m_HeroExperience": exp[1], "m_HeroExpSum": exp[2]}
            ok = got is not None and all(got.get(k) == v for k, v in want_.items())
            print("   lv%-3d got=%s want=%s  %s"
                  % (lv, None if got is None else
                     (got["m_HeroExperience"], got["m_HeroExpSum"]),
                     (exp[1], exp[2]), "OK" if ok else "!!"))
            if not ok:
                fails.append("HeroLevel lv%d 不等" % lv)

    print()
    print("⑧ 行层：Attribute 的 m_ID 含 1..12，且存在非空 m_AttrIcon")
    p = os.path.join(CACHE, "Attribute.bytes")
    if os.path.exists(p):
        d = load_table("Attribute")
        rows = d["rows"]
        print("   行数=%d  %s" % (len(rows), d["reason"]))
        ids = {r.get("m_ID") for r in rows}
        miss = [i for i in range(1, 13) if i not in ids]
        icons = [r.get("m_AttrIcon") for r in rows if r.get("m_AttrIcon")]
        print("   m_ID 覆盖 1..12：%s；非空 m_AttrIcon %d 个，如 %r"
              % ("OK" if not miss else "缺 %s" % miss, len(icons),
                 icons[:3]))
        if miss:
            fails.append("Attribute m_ID 缺 %s" % miss)
        if not icons:
            fails.append("Attribute 无任何非空 m_AttrIcon")

    print()
    print("⑨ 行层：StageStarConditions m_ConditionID 含 1/2/3，m_Desc 为中文三条")
    p = os.path.join(CACHE, "StageStarConditions.bytes")
    if os.path.exists(p):
        d = load_table("StageStarConditions")
        rows = d["rows"]
        print("   行数=%d  %s" % (len(rows), d["reason"]))
        want = {1: "完成关卡", 2: "不损失基地生命", 3: "英雄不死亡"}
        for cid, desc in want.items():
            got = next((r for r in rows if r.get("m_ConditionID") == cid), None)
            g = None if got is None else got.get("m_Desc")
            print("   id=%-3d m_Desc=%-12r want=%r  %s"
                  % (cid, g, desc, "OK" if g == desc else "!!"))
            if g != desc:
                fails.append("StageStarConditions id%d m_Desc 不等" % cid)

    print()
    print("⑩ 行层：Chapter 的 m_ChapterId 含 1001..1011")
    p = os.path.join(CACHE, "Chapter.bytes")
    if os.path.exists(p):
        d = load_table("Chapter")
        rows = d["rows"]
        print("   行数=%d  %s" % (len(rows), d["reason"]))
        ids = {r.get("m_ChapterId") for r in rows}
        miss = [i for i in range(1001, 1012) if i not in ids]
        print("   1001..1011：%s" % ("OK" if not miss else "缺 %s" % miss))
        if miss:
            fails.append("Chapter 缺 %s" % miss)

    print()
    print("⑪ 每张表 C + 8 + dictByteSize == len(file)（容器自洽）")
    bad = []
    files = _cache_files()
    for f in files:
        b = open(os.path.join(CACHE, f), "rb").read()
        d = parse_table(b, decode=False)
        if not d["layout"].get("dict_self_consistent"):
            bad.append(f)
    print("   %d/%d 通过%s" % (len(files) - len(bad), len(files),
                              "" if not bad else "，失败：%s" % bad[:6]))
    if bad:
        fails.append("%d 张表字典恒等式失败" % len(bad))

    print()
    if fails:
        print("行层自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ROWS ALL PASS")
    return 0


if __name__ == "__main__":
    rc = _selftest()
    print()
    print("=" * 60)
    print()
    rc |= _selftest_rows()
    sys.exit(1 if rc else 0)
