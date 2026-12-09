# -*- coding: utf-8 -*-
"""阶段466：把客户端导出的配置表落地成服务端可直接读的 JSON。

【数据从哪来】
  _docs\\r466.out
    = run465.py --lua lua_cfgdump466.lua 的产物（游戏在内存里跑起来后，
      用 Lua 通道直接读 CData_* 单例）。
  为什么必须这么取：队友已用 4 条独立证据证实 **配置表数据不在客户端安装包里**
  （Bytes.bin 的 14 条全是隐私政策 HTML，logic.bin 的 4179 条全是 Lua 5.3 字节码，
   manifest.json 全清单里没有数据文件）。表数据是服务端/CDN 下发的，
  客户端只在运行时把收到的字节填进 CData_*_Element。所以运行时内存是唯一真值源。

【已实证的表结构（465i/j/l）】
  HeroLevel  主键 lv        m_HeroExperience（升到下一级所需）/ m_HeroExpSum（累计）
  Growing    主键 baseId 副键 star   m_Attributes=int[][] [属性id, 值] / m_StarAttributes
  Unit       主键 id        m_Grow / m_Speed / m_BaseSpeed / m_Quality / m_Profession …
  Attribute  主键 id        m_Name / m_Display
  Lottery    主键 poolId

用法：python cfgdata.py          # 解析 _docs\\r466.out，写 _docs\\cfg\\*.json
自检：表行数、Growing 星级键与 VALID_STARS 是否吻合、HeroLevel 是否单调。
"""
import io
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")

DOCS = r"D:\Yx\WOR\_docs"
SRC = os.path.join(DOCS, "r466.out")
OUTDIR = os.path.join(DOCS, "cfg")
# 旧路径 `D:\WOR_Offline\server\cfgdata.json` 随工程搬迁失效，改成从本文件推导
OUT = os.environ.get("WOR_CFGDATA", os.path.join(os.path.dirname(os.path.abspath(__file__)), "cfgdata.json"))

# 表数据。main() 会填它；模块被 import 时自动从 OUT 载入，
# 这样 gamedata / battle_attr 直接 import cfgdata 就能读表，不用重跑 dump。
_doc = {}


def _autoload():
    global _doc
    if _doc:
        return _doc
    try:
        _doc = json.load(io.open(OUT, encoding="utf-8"))
    except Exception as e:
        print("[cfgdata] 载入 %s 失败: %s（先跑 python cfgdata.py）"
              % (OUT, e), file=sys.stderr)
        _doc = {}
    return _doc


_autoload()


def load_segments(path):
    """run465.py 的结果是 'k=v ; k=v ; ...'，配置数据在 C001..C3xx 段里。"""
    raw = io.open(path, encoding="utf-8").read()
    joined = ""
    meta = {}
    for piece in raw.split(" ; "):
        s = piece.strip()
        m = re.match(r"^(?:C(\d{3}))=(.*)$", s, re.S)
        if m:
            joined += m.group(2)
            continue
        m2 = re.match(r"^([A-Za-z_][\w_]*)=(.*)$", s, re.S)
        if m2:
            meta[m2.group(1)] = m2.group(2)
    return joined, meta


def parse_tables(joined):
    """'Name|row@row@@Name2|row@row' -> {name: [ [fields...], ... ]}"""
    out = {}
    for chunk in joined.split("@@"):
        chunk = chunk.strip()
        if not chunk or "|" not in chunk:
            continue
        name, body = chunk.split("|", 1)
        rows = []
        for r in body.split("@"):
            r = r.strip()
            if r:
                rows.append(r.split(","))
        out[name] = rows
    return out


def to_int(s, default=0):
    try:
        return int(s)
    except (TypeError, ValueError):
        try:
            return int(float(s))
        except (TypeError, ValueError):
            return default


def parse_growing(rows):
    """baseId,star,"id:val;id:val","id:val" -> {baseId: {star: {"attr":{...},"sattr":{...}}}}

    内层分隔符是 ';'（不是 ','）—— 外层是 CSV，逗号已经被占用。
    """
    out = {}
    for r in rows:
        if len(r) < 2:
            continue
        bid = to_int(r[0])
        star = to_int(r[1])
        attr = {}
        if len(r) > 2 and r[2]:
            for kv in r[2].split(";"):
                if ":" in kv:
                    k, v = kv.split(":", 1)
                    attr[to_int(k)] = to_int(v)
        sattr = {}
        if len(r) > 3 and r[3]:
            for kv in r[3].split(";"):
                if ":" in kv:
                    k, v = kv.split(":", 1)
                    sattr[to_int(k)] = to_int(v)
        out.setdefault(str(bid), {})[str(star)] = {"attr": attr, "sattr": sattr}
    return out


def parse_herolevel(rows):
    """lv,exp,sum -> {lv: {"exp":..,"sum":..}}"""
    out = {}
    for r in rows:
        if len(r) < 3:
            continue
        lv = to_int(r[0])
        out[str(lv)] = {"exp": to_int(r[1]), "sum": to_int(r[2])}
    return out


UNIT_COLS = ["id", "name", "type", "grow", "quality", "profession",
             "army_profession", "atk_type", "fight_type", "armor_type",
             "position", "speed", "base_speed", "min_speed",
             "atk_speed_threshold", "atk_range_type", "camp", "min_level",
             "skin_id", "fusion_level", "mblock", "mdmg", "move_type", "weight",
             "atk_info", "def_info", "mgf_info", "ms_info", "hp_info",
             "auto_cast_ai_type", "auto_cast_break_type"]


def parse_unit(rows):
    out = {}
    for r in rows:
        if len(r) < 2:
            continue
        d = {}
        for i, k in enumerate(UNIT_COLS):
            if i >= len(r):
                break
            d[k] = r[i] if k == "name" else to_int(r[i])
        out[str(d.get("id", 0))] = d
    return out


ATTR_COLS = ["id", "name", "display", "type"]


def parse_attribute(rows):
    out = {}
    for r in rows:
        if not r:
            continue
        d = {}
        for i, k in enumerate(ATTR_COLS):
            if i >= len(r):
                break
            d[k] = r[i] if k == "name" else to_int(r[i])
        out[str(d["id"])] = d
    return out


LOT_COLS = ["id", "pool_id", "type", "cost_item_id", "cost_num",
            "ten_cost_num", "must_five_num", "up_base_id", "pool_type",
            "open_type", "group"]


def parse_lottery(rows):
    out = {}
    for r in rows:
        if not r:
            continue
        d = {}
        for i, k in enumerate(LOT_COLS):
            if i >= len(r):
                break
            d[k] = to_int(r[i])
        out[str(d["id"])] = d
    return out


# hero_build.VALID_STARS —— 用来交叉验证 Growing 主键是否真的是 baseId
VALID_STARS = {2001: (3, 7), 2002: (4, 7), 2003: (3, 7), 2004: (5, 7),
               2005: (3, 7), 2006: (4, 7), 2007: (2, 7), 2008: (1, 7),
               2009: (4, 7), 2010: (3, 7)}


def main():
    global _doc
    if not os.path.exists(SRC):
        print("缺 %s（先跑 run465.py --lua lua_cfgdump466.lua --tag 466）" % SRC)
        return 1
    joined, meta = load_segments(SRC)
    tables = parse_tables(joined)

    data = {
        "hero_level": parse_herolevel(tables.get("HeroLevel", [])),
        "growing": parse_growing(tables.get("Growing", [])),
        "unit": parse_unit(tables.get("Unit", [])),
        "attribute": parse_attribute(tables.get("Attribute", [])),
        "lottery": parse_lottery(tables.get("Lottery", [])),
        "meta": {
            "source": "客户端运行时 CData_* 单例（Lua 通道直读）",
            "unit_scan_n": meta.get("unit_scan_n"),
            "growing_rows": meta.get("growing_rows"),
        },
    }

    os.makedirs(OUTDIR, exist_ok=True)
    for k in ("hero_level", "growing", "unit", "attribute", "lottery"):
        io.open(os.path.join(OUTDIR, k + ".json"), "w", encoding="utf-8").write(
            json.dumps(data[k], ensure_ascii=False, separators=(",", ":")))
    io.open(OUT, "w", encoding="utf-8").write(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    # 让 import cfgdata 的调用方（gamedata/battle_attr）能直接读表
    _doc = data

    print("表行数：")
    for k in ("hero_level", "growing", "unit", "attribute", "lottery"):
        print("  %-12s %d" % (k, len(data[k])))
    print("输出：%s (%.1f KB)" % (OUT, os.path.getsize(OUT) / 1024.0))

    # ---------------- 自检 ----------------
    fails = []
    print()
    print("① HeroLevel 经验表")
    lv = data["hero_level"]
    mono = True
    prev = -1
    nz = 0
    for i in range(1, 63):
        e = lv.get(str(i), {}).get("sum", 0)
        if e and e <= prev:
            mono = False
        if e:
            prev = e
        if lv.get(str(i), {}).get("exp", 0):
            nz += 1
    print("   有经验值的等级 %d/62，累计值单调=%s" % (nz, mono))
    if nz < 50:
        fails.append("HeroLevel 经验行太少")
    if not mono:
        fails.append("HeroLevel 累计值非单调")
    print("   lv1 exp=%s sum=%s / lv10 exp=%s / lv20 exp=%s / lv50 exp=%s"
          % (lv.get("1", {}).get("exp"), lv.get("1", {}).get("sum"),
             lv.get("10", {}).get("exp"), lv.get("20", {}).get("exp"),
             lv.get("50", {}).get("exp")))

    print()
    print("② Growing 主键=baseId 交叉验证（星级键集合必须等于 VALID_STARS）")
    ok_n = 0
    for bid, (lo, hi) in sorted(VALID_STARS.items()):
        got = data["growing"].get(str(bid))
        if not got:
            print("   [!!] %d 无数据" % bid)
            fails.append("Growing 缺 %d" % bid)
            continue
        stars = sorted(int(s) for s in got)
        exp = list(range(lo, hi + 1))
        good = (stars == exp)
        if good:
            ok_n += 1
        print("   [%s] %-5d keys=%s 期望=%s" % ("OK" if good else "!!", bid,
                                                stars, exp))
        if not good:
            fails.append("Growing %d 星级不符" % bid)
    print("   吻合 %d/%d" % (ok_n, len(VALID_STARS)))

    print()
    print("③ 属性矩阵（attr / sattr 两段都要有内容）")
    # 注意：attr 的键是 **int**（EBattleAttributeType），不是字符串。
    # 用 a.get("7") 永远是 None —— 第一版就是这么误报的。
    ATK, DEF, MGF, HP = 1, 2, 5, 7
    for bid in sorted(VALID_STARS):
        got = data["growing"].get(str(bid), {})
        if not got:
            continue
        lo = min(int(s) for s in got)
        hi = max(int(s) for s in got)
        a_lo = got[str(lo)].get("attr") or {}
        a_hi = got[str(hi)].get("attr") or {}
        s_lo = got[str(lo)].get("sattr") or {}
        print("   %-5d s%d HP=%-6s ATK=%-5s DEF=%-4s MGF=%-4s | s%d HP=%-6s ATK=%-5s | sattr %d 项"
              % (bid, lo, a_lo.get(HP), a_lo.get(ATK), a_lo.get(DEF), a_lo.get(MGF),
                 hi, a_hi.get(HP), a_hi.get(ATK), len(s_lo)))
        if not a_lo.get(HP) or not a_lo.get(ATK):
            fails.append("Growing %d s%d 缺 HP/ATK" % (bid, lo))
        if not a_hi.get(HP):
            fails.append("Growing %d s%d 缺 HP" % (bid, hi))
        # 星级越高 HP / ATK 必须越大
        if a_lo.get(HP) and a_hi.get(HP) and a_hi[HP] <= a_lo[HP]:
            fails.append("Growing %d HP 未随星级增长" % bid)
        if a_lo.get(ATK) and a_hi.get(ATK) and a_hi[ATK] <= a_lo[ATK]:
            fails.append("Growing %d ATK 未随星级增长" % bid)

    print()
    print("④ Unit 表英雄行检查")
    for bid in sorted(VALID_STARS):
        u = data["unit"].get(str(bid))
        if not u or not u.get("name"):
            print("   [!!] Unit %d 缺" % bid)
            fails.append("Unit 缺 %d" % bid)
        else:
            print("   [OK] %-5d %-10s quality=%s grow=%s hp_info=%s atk_info=%s"
                  % (bid, u["name"], u.get("quality"), u.get("grow"),
                     u.get("hp_info"), u.get("atk_info")))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails[:8]))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
