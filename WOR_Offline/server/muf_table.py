# -*- coding: utf-8 -*-
"""muf_table.py - Watcher of Realms 客户端 muf 配置表二进制格式离线解析器（纯 stdlib）。

用法:
    python muf_table.py --selftest                     # 逐表校验断言 + ALL PASS
    python muf_table.py --dump-all <outdir> [--full]    # 导出全部表为 JSON
    python muf_table.py --probe <TableName>            # 打印单表布局与样板行

格式（实证定案，详见 _docs/阶段480_muf离线表解析.md）:
    0     12B   magic b"$muf_table_1"
    12    u8    version (实测 0)
    13    u32   nStrings
    17    ...   字符串池: nStrings × [uvarint len][len 字节, 第 i 字节 XOR (i & 0xFF)]
    pool_end: u8 flag | u32 nRows | u32 nCols | u32 idx_off
    [pool_end+13, idx_off)              行数据区（按索引条目顺序首尾相接，无填充）
    idx_off: u32 idx_bytes | u32 nRows | nRows × 条目
             条目 = [主键分量…][u32 行绝对偏移]
             主键分量: int/uint → 4B 小端; string → [uvarint len][XOR 串]
    文件末尾 == idx_off + 8 + idx_bytes

列来源: dump.cs 的 `class CData_<Name>_Element` 字段声明顺序（去掉 m_bError / nullObj）。
    - 前 k 列为联合主键（k 由索引条目宽度/可解析性判定），值只存在索引条目里，不落行内。
    - 列名以 "m_m" 开头的 string 列是本地化文本，整列不落盘（运行时另有语言表）。
    - 行内: int/uint/float = 定长小端 4B；string = u32 池下标；T[] = [uvarint n][n×元素]；
      T[][] = [uvarint 外层][每项 uvarint 内层][元素…]。
"""

import os
import re
import sys
import json
import struct

MAGIC = b"$muf_table_1"
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, "..", ".."))
DEFAULT_MUF_DIR = os.environ.get("WOR_MUF_DIR", os.path.join(_ROOT, "_docs", "muf"))
DEFAULT_DUMP_CS = os.environ.get(
    "WOR_DUMP_CS", os.path.join(_ROOT, "WOR_Offline", "il2cpp", "out", "dump.cs"))
CFG469 = os.path.join(_HERE, "cfg469.json")

SCALAR = {"bool": 1, "byte": 1, "sbyte": 1, "char": 2, "short": 2, "ushort": 2,
          "int": 4, "uint": 4, "float": 4, "long": 8, "ulong": 8, "double": 8}

# 需要全量导出的表（其余大表可截断）
FULL_TABLES = {"Quest", "QuestComplete", "QuestTab", "MultiDayQuest", "HeroBranchRreward",
               "Stage", "Chapter", "Item", "Unit", "Growing", "DropGroup"}


# ------------------------------------------------------------------ 基础

def _uvarint(b, off):
    v = 0
    shift = 0
    while True:
        c = b[off]
        off += 1
        v |= (c & 0x7F) << shift
        if not (c & 0x80):
            return v, off
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def _xor_str(raw):
    return bytes(c ^ (i & 0xFF) for i, c in enumerate(raw)).decode("utf-8", "surrogateescape")


def split_type(t):
    d = 0
    while t.endswith("[]"):
        t = t[:-2]
        d += 1
    return t, d


# ------------------------------------------------------------------ 头 / 池 / 索引

def parse_header(buf):
    if buf[:12] != MAGIC:
        raise ValueError("bad magic %r" % buf[:12])
    ver = buf[12]
    nstr = struct.unpack_from("<I", buf, 13)[0]
    off = 17
    pool = []
    for _ in range(nstr):
        ln, off = _uvarint(buf, off)
        raw = buf[off:off + ln]
        if len(raw) != ln:
            raise ValueError("pool overrun")
        off += ln
        pool.append(_xor_str(raw))
    pe = off
    if pe + 13 > len(buf):
        raise ValueError("header overrun")
    flag = buf[pe]
    nrows, ncols, idx = struct.unpack_from("<III", buf, pe + 1)
    total = len(buf)
    if not (pe + 13 <= idx <= total - 8):
        raise ValueError("idx_off %d out of range (size %d)" % (idx, total))
    idx_bytes, idx_cnt = struct.unpack_from("<II", buf, idx)
    if idx_cnt != nrows:
        raise ValueError("idx count %d != nRows %d" % (idx_cnt, nrows))
    tail_ok = (idx + 8 + idx_bytes == total)
    if not tail_ok and not (nrows == 0 and idx + 8 <= total and not any(buf[idx + 8:])):
        # 已知唯一例外: AllLanguageTemplete(flag=6, 0 行) 尾部多 8 个 0 字节
        raise ValueError("tail size mismatch: %d+8+%d != %d" % (idx, idx_bytes, total))
    return dict(ver=ver, nstr=nstr, pool=pool, pe=pe, flag=flag, nrows=nrows, ncols=ncols,
                idx=idx, idx_bytes=idx_bytes, data_start=pe + 13, size=total, tail_ok=tail_ok)


def _key_component_size(typ):
    base, depth = split_type(typ)
    if depth or base == "string":
        return None
    return SCALAR.get(base, 4)


def _parse_entries(buf, h, ktypes):
    """返回 (entries, all_strings_in_pool) 或 None。字符串主键允许不在池里（内联键）。"""
    idx, nb, nrows = h["idx"], h["idx_bytes"], h["nrows"]
    if nrows == 0:
        return ([], True) if nb == 0 else None
    p, end = idx + 8, idx + 8 + nb
    sizes = [_key_component_size(t) for t in ktypes]
    poolset = set(h["pool"])
    out, allpool = [], True
    try:
        for _ in range(nrows):
            keys = []
            for typ, sz in zip(ktypes, sizes):
                if sz is not None:
                    if p + sz > end:
                        return None
                    raw = buf[p:p + sz]
                    p += sz
                    if sz == 4:
                        keys.append(struct.unpack("<I", raw)[0])
                    elif sz == 8:
                        keys.append(struct.unpack("<Q", raw)[0])
                    else:
                        keys.append(raw[0])
                else:
                    if split_type(typ)[0] != "string":
                        return None
                    ln, p = _uvarint(buf, p)
                    if p + ln > end:
                        return None
                    s = _xor_str(buf[p:p + ln])
                    p += ln
                    if s not in poolset:
                        allpool = False
                    keys.append(s)
            if p + 4 > end:
                return None
            (ro,) = struct.unpack_from("<I", buf, p)
            p += 4
            out.append((tuple(keys), ro))
    except (ValueError, IndexError, struct.error):
        return None
    return (out, allpool) if p == end else None


def _offsets_ok(entries, h):
    offs = [e[1] for e in entries]
    if len(offs) > 1 and any(offs[i] > offs[i + 1] for i in range(len(offs) - 1)):
        return False
    if offs and (offs[0] != h["data_start"] or offs[-1] > h["idx"]):
        return False
    return True


def parse_index(buf, h, fields=None):
    """判定主键分量类型并解析索引 → (k, ktypes, entries)。entries 已按行偏移排序。

    注: 部分表（SpecialBlock / AccessSource / SpecailEffectList 等）行数据区长度为 0
    （所有行皆空），此时行偏移恒等于 data_start，故允许非严格递增。
    """
    cands = []
    if fields:
        for k in range(1, min(len(fields), 4) + 1):
            cands.append([t for t, _ in fields[:k]])
    else:
        for k in range(1, 4):
            for combo in range(2 ** k):
                cands.append(["string" if combo >> b & 1 else "int" for b in range(k)])
    best = None
    for need_pool in (True, False):
        for ktypes in cands:
            r = _parse_entries(buf, h, ktypes)
            if r is None:
                continue
            ents, allpool = r
            if not _offsets_ok(ents, h):
                continue
            if need_pool and not allpool:
                continue
            best = (ktypes, ents)
            break
        if best:
            break
    if not best:
        raise ValueError("cannot parse index (idx_bytes=%d, nRows=%d)"
                         % (h["idx_bytes"], h["nrows"]))
    ktypes, ents = best
    ks = [e[0][0] for e in ents if isinstance(e[0][0], int)]
    if ks and all(x >= 0x80000000 for x in ks):
        ents = [(tuple(v - (1 << 32) if isinstance(v, int) and v >= 0x80000000 else v
                       for v in kk), o) for kk, o in ents]
    ents.sort(key=lambda e: e[1])
    return len(ktypes), ktypes, ents


# ------------------------------------------------------------------ 值读取

def read_value(buf, pos, end, typ, pool, strict_pool=True):
    base, depth = split_type(typ)
    if depth == 0:
        if base == "string":
            if pos + 4 > end:
                return None, None
            (v,) = struct.unpack_from("<I", buf, pos)
            if strict_pool and v >= len(pool):
                return None, None
            return (pool[v] if v < len(pool) else None), pos + 4
        size = SCALAR.get(base, 4)
        if pos + size > end:
            return None, None
        raw = buf[pos:pos + size]
        if base == "float":
            return struct.unpack("<f", raw)[0], pos + size
        if base == "double":
            return struct.unpack("<d", raw)[0], pos + size
        if base in ("long", "ulong"):
            return struct.unpack("<q", raw)[0], pos + size
        if base == "char":
            return chr(struct.unpack("<H", raw)[0]), pos + size
        if size == 1:
            return raw[0], pos + size
        if size == 2:
            return struct.unpack("<H", raw)[0], pos + size
        return struct.unpack("<I", raw)[0], pos + size
    n, q = _uvarint(buf, pos)
    if q > end or n > (1 << 22):
        return None, None
    items = []
    sub = base + "[]" * (depth - 1)
    for _ in range(n):
        v, q = read_value(buf, q, end, sub, pool, strict_pool)
        if v is None:
            return None, None
        items.append(v)
    return items, q


def consume_all(rows, cols, mask, pool, strict_pool=True):
    """校验: 每行按 mask 跳过/读取后，是否恰好精确吃满行字节。"""
    for r in rows:
        p = 0
        for j, (t, _n) in enumerate(cols):
            if mask >> j & 1:
                continue
            v, q = read_value(r, p, len(r), t, pool, strict_pool)
            if v is None:
                return False
            p = q
        if p != len(r):
            return False
    return True


# ------------------------------------------------------------------ 列集求解

def _search_masks(sample, cols, cand, pool, limit=48):
    """DFS: 逐列决定 跳过/读取，要求所有样本行恰好吃满；返回候选 mask 列表。"""
    nc = len(cols)
    candset = set(cand)
    out = []

    def rec(j, pos, mask):
        if len(out) >= limit:
            return
        if j == nc:
            if all(pos[i] == len(sample[i]) for i in range(len(sample))):
                out.append(mask)
            return
        typ = cols[j][0]
        npos, ok = [], True
        for i, p in enumerate(pos):
            v, q = read_value(sample[i], p, len(sample[i]), typ, pool)
            if v is None:
                ok = False
                break
            npos.append(q)
        if ok:
            rec(j + 1, tuple(npos), mask)
        if j in candset:
            rec(j + 1, pos, mask | (1 << j))

    rec(0, tuple(0 for _ in sample), 0)
    return out


def solve_mask(rows, cols, pool):
    """返回 (mask, method)。优先 m_m 规则；失败则做约束搜索（样本剪枝后全量复核）。"""
    mm = 0
    for j, (t, n) in enumerate(cols):
        if split_type(t)[0] == "string" and n.startswith("m_m"):
            mm |= 1 << j
    if consume_all(rows, cols, mm, pool):
        return mm, "m_m"
    ns = len(rows)
    if ns > 8:
        probes = sorted({0, 1, 2, ns // 3, ns // 2, ns - 2, ns - 1})
        sample = [rows[i] for i in probes if 0 <= i < ns]
    else:
        sample = rows
    cand = [j for j, (t, _n) in enumerate(cols) if split_type(t)[0] == "string"]
    good = [m for m in _search_masks(sample, cols, cand, pool)
            if consume_all(rows, cols, m, pool)]
    if not good:
        good = [m for m in _search_masks(sample, cols, list(range(len(cols))), pool)
                if consume_all(rows, cols, m, pool)]
    if good:
        good.sort(key=lambda m: (bin(m).count("1"), m))
        return good[0], "search"
    return None, "none"


# ------------------------------------------------------------------ 无 schema 兜底

def _read_tokens(row, t):
    """把 row 切成恰好 t 个 token（token = u32 或 [uvarint n][n×u32]），返回列表或 None。"""
    memo = {}

    def go(pos, left):
        if left == 0:
            return [] if pos == len(row) else None
        if (pos, left) in memo:
            return memo[(pos, left)]
        r = None
        if pos + 4 <= len(row):
            tail = go(pos + 4, left - 1)
            if tail is not None:
                r = [struct.unpack_from("<I", row, pos)[0]] + tail
        if r is None and pos < len(row):
            try:
                n, q = _uvarint(row, pos)
            except (ValueError, IndexError):
                n = None
            if n is not None and n <= (1 << 22) and q + 4 * n <= len(row):
                tail = go(q + 4 * n, left - 1)
                if tail is not None:
                    r = [list(struct.unpack_from("<%dI" % n, row, q))] + tail
        memo[(pos, left)] = r
        return r

    return go(0, t)


def generic_rows(rows_bytes):
    """逐行取「最大 token 数」解析 → (t_max, [[值…]…])，短行补 None。

    token = u32 | [uvarint n][n × u32]。schema 未知表（dump.cs 无对应类）的兜底视图。
    """
    hi = max(((len(r) // 4) + 1 for r in rows_bytes), default=0)
    per = []
    for r in rows_bytes:
        vals = []
        for cand in range(hi, 0, -1):
            vals = _read_tokens(r, cand)
            if vals is not None:
                break
        per.append(vals if vals is not None else [])
    tmax = max((len(v) for v in per), default=0)
    return tmax, [list(v) + [None] * (tmax - len(v)) for v in per]


# ------------------------------------------------------------------ dump.cs 类

_CLS_RE = re.compile(r"class CData_([A-Za-z0-9_]+)_Element\b")


def load_classes(dump_path=DEFAULT_DUMP_CS):
    src = open(dump_path, "r", encoding="utf-8", errors="replace").read()
    out = {}
    for m in _CLS_RE.finditer(src):
        name = m.group(1)
        if name in out:
            continue
        j = src.find("{", m.end())
        k = src.find("// Methods", j)
        if k < 0:
            k = src.find("}", j)
        flds = [(fm.group(1), fm.group(2)) for fm in
                re.finditer(r"^\s*public (?!static)([A-Za-z0-9_\[\]<>]+)\s+(\w+);", src[j:k], re.M)]
        flds = [(t, n) for t, n in flds if n not in ("m_bError", "nullObj")]
        if flds:
            out[name] = flds
    return out


# ------------------------------------------------------------------ 主入口

_CACHE = {}


def default_for(typ):
    base, depth = split_type(typ)
    if depth:
        return []
    if base == "string":
        return ""
    if base == "bool":
        return False
    if base in ("float", "double"):
        return 0.0
    return 0


def load_table(name, muf_dir=DEFAULT_MUF_DIR, classes=None):
    """返回 dict(hdr, rows, meta)。结果按 (dir, name) 缓存。"""
    key = (muf_dir, name)
    if key in _CACHE:
        return _CACHE[key]
    if classes is None:
        classes = load_classes()
    buf = open(os.path.join(muf_dir, name + ".bytes"), "rb").read()
    h = parse_header(buf)
    fields = classes.get(name)
    meta = dict(flag=h["flag"], nstr=h["nstr"], nrows=h["nrows"], ncols=h["ncols"],
                ver=h["ver"], size=h["size"], layout="ok", skipped=[], keycols=1,
                keytypes=[], partial=False)
    k, ktypes, ents = parse_index(buf, h, fields)
    meta["keycols"], meta["keytypes"] = k, list(ktypes)
    offs = [e[1] for e in ents] + [h["idx"]]
    rows_bytes = [buf[offs[i]:offs[i + 1]] for i in range(len(ents))]
    keys = [e[0] for e in ents]
    all_empty = bool(rows_bytes) and all(len(r) == 0 for r in rows_bytes)

    if fields:
        cols = fields[k:]
        if all_empty:
            # 行数据区长度为 0（SpecialBlock / AccessSource / SpecailEffectList 等）
            mask, method = 0, "empty-rows"
        else:
            mask, method = solve_mask(rows_bytes, cols, h["pool"])
        if mask is None:
            # 布局求解失败（已知: flag=3 的 MultiLanguage / Nationality / ShowMessage）
            # → 退化为「原始 u32 视图」，列名 c0..cN，键列名照旧
            meta["layout"] = "raw-u32"
            meta["partial"] = True
            meta["schema_unknown"] = True
            keynames = [n for _t, n in fields[:k]]
            tmax, grow = generic_rows(rows_bytes)
            hdr = keynames + ["c%d" % i for i in range(tmax)]
            out = [list(keys[i]) + grow[i] for i in range(len(keys))]
            res = dict(hdr=hdr, rows=out, meta=meta)
            _CACHE[key] = res
            return res
        meta["layout"] = method
        meta["skipped"] = [n for j, (_t, n) in enumerate(cols) if mask >> j & 1]
        hdr = [n for _t, n in fields]
        out = []
        for i, rb in enumerate(rows_bytes):
            vals = list(keys[i])
            p = 0
            bad = False
            for j, (t, n) in enumerate(cols):
                if mask >> j & 1:
                    vals.append(None)
                    continue
                if all_empty:
                    vals.append(default_for(t))
                    continue
                v, p = read_value(rb, p, len(rb), t, h["pool"])
                if v is None:
                    bad = True
                    break
                vals.append(v)
            if bad or (not all_empty and p != len(rb)):
                meta["partial"] = True
                vals = list(keys[i]) + [None] * len(cols)
            out.append(vals)
    else:
        # dump.cs 里没有该表的类 → 通用兜底（列名 c0..cN，schema 未知）
        t, grow = generic_rows(rows_bytes)
        meta["layout"] = "generic"
        meta["schema_unknown"] = True
        keynames = [n for _t, n in fields[:k]] if fields else ["k%d" % i for i in range(k)]
        hdr = list(keynames) + ["c%d" % i for i in range(t)]
        out = [list(keys[i]) + grow[i] for i in range(len(keys))]
    res = dict(hdr=hdr, rows=out, meta=meta)
    _CACHE[key] = res
    return res


def load(name, muf_dir=DEFAULT_MUF_DIR):
    t = load_table(name, muf_dir)
    return {"hdr": t["hdr"], "rows": t["rows"]}


def all_tables(muf_dir=DEFAULT_MUF_DIR):
    return sorted(f[:-6] for f in os.listdir(muf_dir) if f.endswith(".bytes"))


def dump_all(outdir, muf_dir=DEFAULT_MUF_DIR, truncate=3000, verbose=True):
    os.makedirs(outdir, exist_ok=True)
    classes = load_classes()
    summary = {}
    for name in all_tables(muf_dir):
        try:
            t = load_table(name, muf_dir, classes)
        except Exception as e:              # 单表失败不影响整体导出
            summary[name] = (0, 0, "ERROR:%r" % (e,))
            if verbose:
                print("  %-34s ERROR %r" % (name, e))
            continue
        rows = t["rows"]
        cut = 0
        if name not in FULL_TABLES and len(rows) > truncate:
            cut = len(rows) - truncate
            rows = rows[:truncate]
        doc = dict(meta=t["meta"], hdr=t["hdr"], rows=rows)
        if cut:
            doc["meta"] = dict(doc["meta"], truncated="%d/%d" % (truncate, len(t["rows"])))
        with open(os.path.join(outdir, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        summary[name] = (len(t["rows"]), len(rows), t["meta"]["layout"])
        if verbose:
            print("  %-34s rows=%-6d out=%-6d layout=%s"
                  % (name, len(t["rows"]), len(rows), t["meta"]["layout"]))
    return summary


# ------------------------------------------------------------------ cfg469 比对工具

def _norm_tokens(v):
    """比较用归一化: None 与 "" 等价；',' ';' 视作分隔符（运行时导出把它们翻成了空格）。"""
    if v is None:
        return []
    if isinstance(v, bool):
        return ["1" if v else "0"]
    if isinstance(v, (list, tuple)):
        out = []
        for x in v:
            out.extend(_norm_tokens(x))
        return out
    if isinstance(v, float):
        return ["%g" % v]
    s = str(v)
    if s == "":
        return []
    return s.replace(",", " ").replace(";", " ").split()


# cfg469 的列名与本项目 dump.cs 字段名不一致的表（运行时导出走的是 Lua 侧名字）
ALIAS = {
    "Growing": {"baseId": "m_ID", "star": "m_StarLevel", "attributes": "m_Attributes",
                "starAttributes": "m_StarAttributes"},
    "StageWave": {"waveId": "m_WaveId", "waveIndex": "m_WaveIndex", "waveCount": "m_WaveCount",
                  "monsterId": "m_MonsterId", "monsterNum": "m_MonsterNum",
                  "startTime": "m_StartTime", "refreshDelay": "m_RefreshDelayTime",
                  "pathId": "m_PathId", "isShowPath": "m_IsShowPath",
                  "controlerUid": "m_ControlerUid", "preWaveIndex": "m_PreWaveIndex",
                  "refreshTime": "m_RefreshTime"},
}


def _parts_match(mine, cfg_str):
    """cfg 串含 U+FFFD 时（cfg469 自身编码损坏），用切出的非空片段按序匹配。"""
    s = "" if mine is None else str(mine)
    pos = 0
    for part in cfg_str.split("\ufffd"):
        if not part:
            continue
        i = s.find(part, pos)
        if i < 0:
            return False
        pos = i + len(part)
    return True


STRICT = ["Attribute", "ItemQuality", "HeroLevel", "UpStar", "EquipIntensifyExp", "Quest"]
EXTRA = ["StageStarConditions", "EquipSuit", "EquipBase", "Artifact", "Chapter", "Shop",
         "Item", "Unit", "Growing", "DropGroup", "QuestTab", "QuestComplete", "StageWave"]


def _selftest_table(name, cfg, muf_dir, verbose=True):
    t = load_table(name, muf_dir)
    hdr, rows = t["hdr"], t["rows"]
    tt = cfg["tables"][name]
    chdr = [ALIAS.get(name, {}).get(c, c) for c in tt["hdr"]]
    keyname = chdr[0]
    ki = hdr.index(keyname) if keyname in hdr else 0
    skipped = set(t["meta"].get("skipped") or [])
    groups = {}
    for r in rows:                  # 同主键可能多行（如 Growing 的 baseId 重复）
        groups.setdefault(r[ki], []).append(r)
    cgroups = {}
    for crow in tt["rows"]:
        cgroups.setdefault(crow[0], []).append(crow)
    st = dict(asserts=0, bad=0, miss=0, skipped=0, uncompared=0, cfg_broken=0, first_diff=None)
    for ck, crows in cgroups.items():
        mine = groups.get(ck, [])
        if not mine:
            st["miss"] += len(crows)
            continue
        if len(mine) != len(crows):
            st["miss"] += abs(len(mine) - len(crows))
        for i, crow in enumerate(crows):
            if i >= len(mine):
                break
            r = mine[i]
            for j, cname in enumerate(chdr):
                if j == 0:
                    continue
                if cname not in hdr:
                    st["uncompared"] += 1
                    if st["first_diff"] is None:
                        st["first_diff"] = ("列不存在于 muf", "key=%r" % (crow[0],), cname,
                                            None, crow[j])
                    continue
                mv = r[hdr.index(cname)]
                if cname in skipped:
                    st["skipped"] += 1
                    continue
                cs = crow[j]
                if isinstance(cs, str) and "\ufffd" in cs:
                    st["asserts"] += 1
                    st["cfg_broken"] += 1
                    if not _parts_match(mv, cs) and st["first_diff"] is None:
                        st["bad"] += 1
                        st["first_diff"] = ("值不等(cfg含替换字符)", "key=%r" % (crow[0],),
                                            cname, mv, cs)
                    continue
                a, b = _norm_tokens(mv), _norm_tokens(cs)
                st["asserts"] += 1
                if a != b:
                    st["bad"] += 1
                    if st["first_diff"] is None:
                        st["first_diff"] = ("值不等", "key=%r" % (crow[0],), cname, mv, cs)
    if verbose:
        flag = "PASS" if st["bad"] == 0 else "FAIL"
        extra = ""
        if st["first_diff"]:
            extra = " | 首差异: %s %s %s muf=%r cfg=%r" % (
                st["first_diff"][0], st["first_diff"][1], st["first_diff"][2],
                st["first_diff"][3], st["first_diff"][4])
        print("  [%-4s] %-22s 断言=%-6d 不等=%-5d cfg有muf无=%-4d 本地化跳过=%-5d "
              "名不匹配=%-4d cfg损坏=%d%s"
              % (flag, name, st["asserts"], st["bad"], st["miss"], st["skipped"],
                 st["uncompared"], st["cfg_broken"], extra))
    return st


def selftest(muf_dir=DEFAULT_MUF_DIR, cfg_path=CFG469, verbose=True):
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    classes = load_classes()
    total = dict(asserts=0, bad=0, miss=0, skipped=0)
    print("=" * 84)
    print("muf 表格式自检 —— 与 cfg469.json（客户端运行时 Lua 导出）逐行逐列比对")
    print("=" * 84)
    fails = []
    print("[format] 头 / 池 / 表头 / 索引 / 尾部对齐")
    ok_files = 0
    names = all_tables(muf_dir)
    for nm in names:
        buf = open(os.path.join(muf_dir, nm + ".bytes"), "rb").read()
        try:
            h = parse_header(buf)
            assert h["tail_ok"] or h["nrows"] == 0
            k, kt, ents = parse_index(buf, h, classes.get(nm))
            assert len(ents) == h["nrows"]
            ok_files += 1
        except Exception as e:
            fails.append((nm, repr(e)))
    print("  [%-4s] %d/%d 张表结构自校验通过"
          % ("PASS" if not fails else "FAIL", ok_files, len(names)))
    for nm, e in fails[:10]:
        print("        !! %s %s" % (nm, e))

    print("[truth] 与 cfg469 比对（%s 必须严格通过）" % "/".join(STRICT))
    for nm in STRICT + EXTRA:
        if nm not in cfg["tables"]:
            continue
        s = _selftest_table(nm, cfg, muf_dir, verbose)
        for kk in ("asserts", "bad", "miss", "skipped"):
            total[kk] += s[kk]
        if s["bad"] and nm in STRICT:
            fails.append((nm, "值不等 %d" % s["bad"]))
    print("-" * 84)
    print("总计: 断言 %d 条, 不等 %d 条, cfg469 有而 muf 无的行 %d 行, 本地化列跳过 %d 个值"
          % (total["asserts"], total["bad"], total["miss"], total["skipped"]))
    if fails:
        print("SELFTEST FAIL: %d 项" % len(fails))
        for f in fails[:20]:
            print("   ", f)
        return False
    if total["asserts"] < 300:
        print("SELFTEST FAIL: 断言数不足 300（实际 %d）" % total["asserts"])
        return False
    print("ALL PASS")
    return True


def probe(name, muf_dir=DEFAULT_MUF_DIR, nrows=3):
    t = load_table(name, muf_dir)
    m = t["meta"]
    print("%s: nRows=%d nCols=%d nstr=%d flag=%d size=%d keycols=%s layout=%s"
          % (name, m["nrows"], m["ncols"], m["nstr"], m["flag"], m["size"],
             m["keycols"], m["layout"]))
    if m.get("skipped"):
        print("  不落盘列: %s" % ", ".join(m["skipped"]))
    print("  hdr: %s" % t["hdr"])
    for r in t["rows"][:nrows]:
        print("  row: %s" % (r,))


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    except Exception:
        pass
    if "--selftest" in argv:
        return 0 if selftest() else 1
    if "--dump-all" in argv:
        out = argv[argv.index("--dump-all") + 1]
        full = "--full" in argv
        summary = dump_all(out, truncate=10 ** 12 if full else 3000)
        bad = [n for n, (_a, _b, l) in summary.items() if "ERROR" in str(l)]
        print("导出 %d 张表 → %s" % (len(summary), out))
        if bad:
            print("  失败 %d 张: %s" % (len(bad), bad[:20]))
        return 0
    if "--probe" in argv:
        probe(argv[argv.index("--probe") + 1])
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
