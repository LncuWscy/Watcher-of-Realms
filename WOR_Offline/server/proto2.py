# -*- coding: utf-8 -*-
"""WOR 本地私服 —— 权威 SDP 编解码器（阶段465）。

【相对 sc_build.py 的根本改进】
  sc_build 的字段表来自 lua_all_scspecs.lua 的**顶层**导出，元素类型全是 "TB"，
  于是 `vStageList" 之类的容器只能写空 —— 这正是「48 个 SC 里 45 个是 70 80」
  的直接原因：不是服务端不想填，是**不知道元素结构的 tag**。

  proto2.json 把容器元素的定义也挖出来了（926 个来自客户端 Lua 侧
  TableType.InnerType，191 个由 dump.cs 的泛型补），并且
  verify_proto2.py 用客户端自己的 `def.new()+def.pack()` 字节
  （_docs/proto_all.json 的 empty_hex）做了 **2422/2422** 的 tag 级反验。

【为什么必须用客户端导出的 tag，不能用 dump.cs 的字段顺序】
  dump.cs 的声明顺序 = 客户端 Definition 的索引序，但 **tag 有跳号**：
      CmdHeroData 17 字段，tag = 0,1,2,3,5,6,10,11,12,13,16,17,18,19,20,21,22
  按下标当 tag 会把客户端结构写坏（阶段396 之前一直吃亏在这）。

用法：
    from proto2 import enc, enc_wrap, sc_body, struct_fields
    body = enc_wrap(10602, {"vStageList": [{"iStageId": 1001001, "iScore": 3}]})
    # -> 可直接塞进 build_rsp 的完整 SC 字节（含外层 SBeg(0)/SEnd(0)）

自检：python proto2.py
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sdp import (w_sbeg, w_send, w_pos, w_neg, w_str, w_f32, w_dbl,
                 w_header, w_varint, T_VEC, T_MAP)

# ★ 阶段5xx-fix：候选路径按顺序找，**第一个存在的**才算数。
#   历史：这里先算了一个相对路径，紧接着又被作者机器上的 `D:\Yx\WOR\_docs` 覆盖，
#   换机器/改目录后两者都不存在 ⇒ `_doc` 是空表 ⇒ 所有 SC 编码成 `70 80`（字段全丢），
#   抽卡保底进度「永远是 0」的现场有一半就是这么来的。
_HERE_DIR = os.path.dirname(os.path.abspath(__file__))
_SRV_ROOT = os.path.dirname(_HERE_DIR)          # …\WOR_Offline
PROTO2_CANDIDATES = [os.environ.get("WOR_PROTO2") or "",
                     os.path.join(_SRV_ROOT, "_docs", "proto2.json"),
                     os.path.join(os.path.dirname(_SRV_ROOT), "_docs", "proto2.json"),
                     os.path.join(_HERE_DIR, "proto2.json"),
                     r"D:\Yx\WOR\_docs\proto2.json"]
PROTO2 = next((p for p in PROTO2_CANDIDATES if p and os.path.isfile(p)),
              PROTO2_CANDIDATES[1])

OUT_SBEG = 0        # 所有 SC 外层边界实测为 SBeg(0)/SEnd(0)
OUT_SEND = 0

_doc = {"sc": {}, "struct": {}}


def _load(path=None):
    p = path or PROTO2
    try:
        d = json.load(io.open(p, encoding="utf-8"))
        _doc["sc"] = d.get("sc") or {}
        _doc["struct"] = d.get("struct") or {}
        # Cmd_Hero_EditTeam_CS.mTeam: native base-ID trial team and UID teams
        # share this map<uint32, vector<CmdHeroTeam>> container.
        for spec in (_doc['sc'].get('10403'), {'fields': _doc['struct'].get('Cmd_Hero_EditTeam_CS', [])}):
            for f in (spec or {}).get('fields', []):
                if f['name'] == 'mTeam':
                    f['tc'] = 'map:8,vec:CmdHeroTeam'
        # EquipSchemeData.vEquipIds is vector<uint64>, confirmed by the native
        # Definition's InnerType=8. The old export left this container as TB.
        for f in (_doc['struct'].get('EquipSchemeData') or []):
            if f.get('name') == 'vEquipIds':
                f['tc'] = 'vec:8'
        # Original ProtoGameStructs Definition: key affixes, per-wave chest
        # containers and the last attempt's chest sources (not opened loot).
        for f in _doc['struct'].get('CmdExpeditionKey', []):
            tc = {'vDifficultyId': 'vec:8',
                  'mWaveReward': 'map:8,vec:CmdIDNum',
                  'mMonsterSpecialReward': 'map:8,vec:CmdIDNum',
                  'vLastTimeReward': 'vec:CmdIDNum'}.get(f['name'])
            if tc:
                f['tc'] = tc
        for spec in (_doc['sc'].get('30210', {}),
                     {'fields': _doc['struct'].get('Cmd_Expedition_DrawRewardBatch_SC', [])}):
            for f in spec.get('fields', []):
                if f['name'] == 'mWaveReward':
                    f['tc'] = 'map:8,vec:CmdWaveReward'
        # Native CmdEquipThumbData uses vectors of attribute/suit IDs.
        for f in (_doc['struct'].get('CmdEquipThumbData') or []):
            if f.get('name') in ('vSuits', 'vMasterAttrs', 'vViceAttrs', 'vMustHaveAttrs'):
                f['tc'] = 'vec:8'
        # The Lua export only exposes these nested containers as ``TB``.  The
        # concrete type is visible from the Stage handlers: chapter id -> the
        # list of score thresholds already claimed.  Without this override the
        # encoder writes an incomplete map and the client keeps every chapter
        # chest highlighted after it has been claimed.
        for f in (_doc["sc"].get("10602", {}).get("fields") or []):
            if f.get("name") in ("mChapterTotalScoreRewardRecord",
                                 "mChapterTypeTotalScoreRewardRecord"):
                f["tc"] = "map:8,vec:8"
        for f in (_doc["sc"].get("21812", {}).get("fields") or []):
            if f.get("name") == "mStageLevel2Reward":
                f["tc"] = "map:8,vec:CmdIDNum"
        # Verified from the live client's Definition.InnerType.  Arena result
        # playback waits for this report, including the attacking player's row.
        for name, field, tc in (
                ("CmdGroupStoreInfo", "vHeroInfos", "vec:CmdGroupStoreHeroInfo"),
                ("CmdGroupStoreHeroInfo", "vEquips", "vec:8"),
                ("CmdBestStageRecord", "vFightHero", "vec:CmdStageHeroTeam"),
                ("BasicPvpReportData", "vPlayerData", "vec:BasicPvpReportPlayerData"),
                ("BasicPvpReportPlayerData", "vHeroData", "vec:BasicPvpReportHeroData"),
                ("CmdCampBase", "vAcceptedQuest", "vec:8"),
                ("CmdBuildingFarmLand", "vFarmland", "vec:CmdResource"),
                ("CmdBuildingLumberyard", "vLumberyard", "vec:CmdResource"),
                ("CmdBuildingGoldMine", "vResource", "vec:CmdResource"),
                ("CmdBuildingGoldMine", "vGeneratedResources", "vec:CmdIDNum"),
                ("CmdBuildingExchange", "vOrder", "vec:CmdOrder"),
                ("CmdBuildingExchange", "vProduct", "vec:CmdCampsiteProduct"),
                ("CmdOrder", "vCost", "vec:CmdIDNum"),
                ("CmdOrder", "vReward", "vec:CmdIDNum")):
            for f in (_doc["struct"].get(name) or []):
                if f.get("name") == field:
                    f["tc"] = tc
        # Verified against native ProtoGameBeast Definition container types.
        for name, field, tc in (
                ('CmdAllBeastInfo', 'mBeastInfo', 'map:8,CmdBeastInfo'),
                ('CmdBeastInfo', 'vAttrList', 'vec:CmdBeastAttr'),
                ('CmdBeastInfo', 'vAcquiredOnceEventReward', 'vec:8'),
                ('BeastEventEffectResult', 'vReward', 'vec:CmdIDNum')):
            for f in _doc['struct'].get(name, []):
                if f['name'] == field:
                    f['tc'] = tc
        # Native GalleryOfWar Definition fields, verified in the 1.6.39 client.
        for name, fields in {
                'GalleryOfWarHeroProfile': [
                    ('uiHeroId', 0, '8'), ('uiBaseId', 1, '8'), ('uiLevel', 2, '8'),
                    ('uiSublimLevel', 3, '8'), ('uiAwakeningFlag', 4, '8'),
                    ('uiSkinId', 5, '8'), ('uiStarLevel', 6, '8'),
                    ('mSkillLevel', 7, 'map:8,8'), ('uiHeroShapeId', 8, '8'),
                    ('bIsHiddenShape', 9, '1')],
                'GalleryOfWarBossProgress': [
                    ('uiBossId', 0, '8'), ('ulBeginHp', 1, '10'), ('ulEndHp', 2, '10'),
                    ('bKilled', 5, '1'), ('ulBossMaxHp', 6, '10')],
        }.items():
            _doc['struct'][name] = [dict(name=n, tag=t, tc=c) for n, t, c in fields]
        for field in _doc['struct'].get('CmdGalleryOfWarRankContent', []):
            if field['name'] == 'vBestRecord':
                field['tc'] = 'vec:GalleryOfWarFightRecord'
        for name, fields in {
                'BossRushHeroProfile': [
                    ('iHeroId',0,'8'),('iLevel',1,'8'),('iStarLevel',2,'8'),
                    ('iAwakeningFlag',3,'8'),('iSublimLevel',4,'8'),('iSkinId',5,'8'),
                    ('iSufferNum',6,'10'),('iDamageNum',7,'10'),('iTreatNum',8,'10'),
                    ('iBaseId',9,'8'),('ulOverflowDamageNum',10,'10'),
                    ('ulOverflowTreatNum',11,'10'),('uiHeroShapeId',12,'8'),('bIsHiddenShape',13,'1')],
                'BossRushHistoryHeroProfile': [
                    ('iBaseId',0,'8'),('iLevel',1,'8'),('iSublimLevel',2,'8'),
                    ('iAwakeningFlag',3,'8'),('iSkinId',4,'8'),
                    ('uiHeroShapeId',5,'8'),('bIsHiddenShape',6,'1')],
        }.items():
            _doc['struct'][name]=[dict(name=n,tag=t,tc=c) for n,t,c in fields]
        for name, field, tc in (
                ('BossRushEveryIssue','mBossDetail','map:8,BossDetail'),
                ('BossDetail','mRankScoreRewardEveryDay','map:8,8'),
                ('BossRushRecord','vHero','vec:BossRushHistoryHeroProfile'),
                ('BossFightReportUnit','vHeroProfileData','vec:BossRushHeroProfile'),
                ('BossRushHeroData','mSkillLevel','map:8,8'),
                ('BossRushHeroData','vEquipData','vec:CmdEquipData'),
                ('CmdBossRushRankUnit','vHeroData','vec:BossRushHeroData')):
            for item in _doc['struct'].get(name,[]):
                if item['name']==field:
                    item['tc']=tc
        # CmdSoldierFight's tags 0..4 are verified against its native Pack
        # method (GameAssembly.dll RVA 0x2BFF710), not inferred field order.
        _doc['struct']['CmdSoldierFight'] = [dict(name=n, tag=t, tc=c) for n,t,c in (
            ('iId',0,'8'), ('iLevel',1,'8'), ('vSkills',2,'vec:CmdIDNum'),
            ('mAttr',3,'map:8,8'), ('iPower',4,'8'))]
        _doc['struct']['LocalSoldierHeroTeam'] = [
            dict(name='vHeros', tag=0, tc='vec:CmdHeroEmbattleData')]
        soldier_types = {
            'CmdSoldierTeam': {'vSoldiers': 'vec:8'},
            'CmdSoldierLotteryAllRecord': {'vRecord': 'vec:CmdSoldierLotteryRecord'},
            'CmdSoldierLotteryRecord': {'vItems': 'vec:CmdIDNum'},
            'Cmd_GVG_GetBarracksInfo_SC': {'mHeroTeams': 'map:8,map:8,LocalSoldierHeroTeam'},
        }
        for name, types in soldier_types.items():
            for field in _doc['struct'].get(name, []):
                if field['name'] in types:
                    field['tc'] = types[field['name']]
            for spec in _doc['sc'].values():
                if spec['name'] == name:
                    for field in spec['fields']:
                        if field['name'] in types:
                            field['tc'] = types[field['name']]
    except Exception as e:
        print("[proto2] 载入 %s 失败: %s" % (p, e), file=sys.stderr)
    return _doc


_load()

SC = lambda: _doc["sc"]
ST = lambda: _doc["struct"]


def sc_spec(sc_id):
    return _doc["sc"].get(str(sc_id))


def struct_fields(name):
    return _doc["struct"].get(name)


def sc_name(sc_id):
    sp = sc_spec(sc_id)
    return sp["name"] if sp else None


# ---------------------------------------------------------------- 编码核心
def _is_num_tc(tc):
    return tc is not None and not tc.startswith(("T:", "vec:", "map:"))


def _enc_num(tag, v):
    iv = int(v)
    if iv < 0:
        return w_neg(tag, -iv)
    return w_pos(tag, iv)


def force0(v=0):
    """把「值为 0 但必须写出来」的字段包起来。

    【为什么需要这个（阶段489）】
      proto2 的默认规则是「值为默认值就整个省略」，这是照客户端 `def.pack()`
      学的。但那条规则只适用于**客户端自己发包**；服务端下发 `20008
      Cmd_Push_SetHeroData` 时情况不同 —— 客户端 handler 是
      `m_CharactorDatas[iHeroId] = 那条数据`（**整对象替换**，见
      GameData/HeroData#main/78），字段缺失 = Lua 里读到 nil。

      实测后果（`IsHeroCanStarUp` #main/84 pc117）：
          R15 = R14['iSublimLevel']
          LT  if K17=0 lt R15        <- `0 < nil` 在 Lua 5.3 直接抛
      所以「升华 0 级」这种最常见的状态反而必须显式写 `00 00`。

    用法：
        builders.hero_data(..., sublim=proto2.force0(0))
    编码层见到这个标记就强制写，不再按「非默认值才写」处理。
    """
    return {"__force__": True, "value": v}


def _is_force(v):
    return isinstance(v, dict) and v.get("__force__") is True


def _enc_fields(fields, values, depth):
    """按字段表顺序写。

    【写不写的判据 —— 客户端 def.pack() 的实测行为】
      只有「值不是默认值」的字段才被写出来；容器为空、嵌套结构为空、
      数值为 0、字符串为空，**一律整个省略**。
      证据（lua_probe_veclen465.lua，客户端自己 pack 出来的字节）：
        给 CmdStageData 只设 4 个字段 ->
          70 00 aa8c3d 01 03 02 01 0e 01 80
        即 tag0/1/2/14 四个字段 + SEnd，vFinishedCondition(tag7)、
        vBranchReward(tag11) 这些空容器**一个字节都没写**。

      这条规则同时也是「多元素容器能不能对齐」的前提：一旦给空容器塞
      了 header+count，元素长度就变了，后面的元素全部错位。
    """
    out = bytearray()
    # 同 _enc_struct_elem：静默截断会造出「空 body 但有外层头」的坏字节。
    if depth > 24:
        raise ValueError("proto2: 字段表嵌套过深 depth=%d（拒绝静默截断）" % depth)
    for f in fields:
        name, tag, tc = f["name"], f["tag"], f["tc"]
        req = f.get("req")
        # force0 标记：值为 0 也必须写出（见 force0() 的说明）
        forced = False
        if name in values and _is_force(values[name]):
            values = dict(values)
            values[name] = values[name].get("value")
            forced = True
        if name not in values:
            # 必填字段即使没给值也要写（客户端 Unpack 靠这个区分 nil 与默认值）
            if not req:
                continue
            v = None
        else:
            v = values[name]
            if v is None and not req:
                continue

        if tc is None:
            # 元素类型客户端没导出（proto2 里 tc=None 的 311 个字段之一）。
            # 三个可选写法，按优先级：
            #   {"__raw": bytes}  调用方给权威字节（最安全）
            #   list[int] / list[str]  按元素值本身推类型
            #   其它 -> 写空容器（宁可空，也不写坏结构）
            #
            # ★ `{"__raw": b}` 必须最先判 —— 它是个 dict，不先拦就会被下面
            #   的 `isinstance(v, dict)` 当成 map 编码（写成 T_MAP + 键值对），
            #   解析直接报「缺 SEnd」。阶段489 的 10496 vData 就是踩这个。
            if isinstance(v, dict) and "__raw" in v:
                out += bytes(v["__raw"])
                continue
            if isinstance(v, dict) and v:
                out += (w_header(tag, T_MAP) + w_varint(len(v)) +
                        _enc_map_body(None, None, v, depth))
            elif isinstance(v, (list, tuple)) and v:
                out += (w_header(tag, T_VEC) + w_varint(len(v)) +
                        _enc_guessed_vec(v, depth))
            continue

        if tc.startswith("T:"):
            sn = tc[2:]
            out += (w_sbeg(tag) + _enc_struct_body(
                sn, v if isinstance(v, dict) else {}, depth + 1) + w_send(0))
            continue

        if tc.startswith("vec:"):
            if isinstance(v, dict):
                v = list(v.values())
            if not isinstance(v, (list, tuple)) or (not v and not forced):
                continue
            out += _enc_vec(tag, tc[4:], v, depth)
            continue

        if tc.startswith("map:"):
            kt, _, vt = tc[4:].partition(",")
            if isinstance(v, (list, tuple)):
                v = dict(v)
            if not isinstance(v, dict) or not v:
                continue
            out += _enc_map(tag, kt, vt, v, depth)
            continue

        if tc == "13":
            if isinstance(v, bytes):
                if v or req or forced:
                    out += w_str(tag, v or b"")
            elif v or req or forced:
                out += w_str(tag, str(v or ""))
            continue
        if tc in ("11", "12"):
            if v or req or forced:
                out += (w_f32 if tc == "11" else w_dbl)(tag, float(v or 0))
            continue
        iv = int(v or 0)
        if iv or req or forced:
            out += _enc_num(tag, iv)
    return bytes(out)


def _enc_struct_body(name, values, depth):
    fields = _doc["struct"].get(name)
    if fields is None:
        return b""
    return _enc_fields(fields, values if isinstance(values, dict) else {}, depth)


def _enc_struct_elem(name, item, depth):
    """容器里的元素：SBeg(tag=0) + 字段 + SEnd(0)。

    收口方式由 lua_probe_veclen465.lua 的实测字节确定（见模块顶部证据），
    单元素与多元素必须用同一套，否则 2 个以上元素会位移。

    ★ 阶段485d：深度上限从 8 提到 24，且**不再静默返回空字节**。
      原来的 `if depth > 8: return b""` 会把深层元素悄悄吃掉而字段头照写，
      造出「容器声明 N 个元素、实际一个都没有」的字节 —— 客户端 unpack 直接失败，
      而且服务端日志、自家解析器都看不出问题（自解析也是同一个截断规则，照样自洽）。
      商店价格就在 depth=10：ActCommonCfgShop→vProductType→vShopConifg→vConfig
      →ActClientShopvConfig→vPriceIdAndNum→CmdIDNum。这就是「商品全都不显示、
      价格恒免费」的真凶。
      现在超深会抛错，逼调用方看见，而不是造出半截字节。
    """
    if depth > 24:
        raise ValueError("proto2: 结构嵌套过深 depth=%d name=%s（拒绝静默截断）"
                         % (depth, name))
    return w_sbeg(0) + _enc_struct_body(name, item if isinstance(item, dict) else {},
                                        depth + 1) + w_send(0)


def _enc_elem(tc, item, depth):
    """写一个容器元素（不含外层 tag）。

    tc 有三种形态，别只看前缀就下结论：
      'CmdIDNum'      元素是**裸结构名**（vec:CmdIDNum 剥出来的）
      'T:CmdIDNum'    元素是结构（少数 map 值会出现）
      '8' / '13' …    元素是数值/字符串
      'vec:8'         元素本身又是一个列表（XList<XList<...>>）
    """
    if tc is None:
        return b""
    if tc.startswith("T:"):
        tc = tc[2:]
    if tc in ("11", "12"):
        return (w_f32 if tc == "11" else w_dbl)(0, float(item or 0))
    if tc in ("8", "1", "9", "10"):
        return _enc_num(0, item or 0)
    if tc == "13":
        return w_str(0, item if isinstance(item, bytes) else str(item or ""))
    if tc.startswith("vec:"):
        return _enc_vec(0, tc[4:], item if isinstance(item, (list, tuple)) else [],
                        depth + 1)
    if tc.startswith("map:"):
        kt, _, vt = tc[4:].partition(",")
        return _enc_map(0, kt, vt, item, depth + 1)
    if tc in _doc["struct"]:
        return _enc_struct_elem(tc, item, depth + 1)
    return b""


def _enc_vec(tag, elem, items, depth):
    if items is None:
        items = []
    if isinstance(items, dict):
        items = list(items.values())
    if not isinstance(items, (list, tuple)):
        items = []
    out = bytearray(w_header(tag, T_VEC))
    out += w_varint(len(items))
    for it in items:
        if isinstance(it, (bytes, bytearray)):
            out += bytes(it)
        else:
            out += _enc_elem(elem, it, depth + 1)
    return bytes(out)


def _enc_map(tag, kt, vt, pairs, depth):
    if pairs is None:
        pairs = {}
    if isinstance(pairs, dict):
        items = list(pairs.items())
    elif isinstance(pairs, (list, tuple)):
        items = list(pairs)
    else:
        items = []
    out = bytearray(w_header(tag, T_MAP))
    out += w_varint(len(items))
    for k, v in items:
        out += _enc_elem(kt, k, depth + 1)
        out += _enc_elem(vt, v, depth + 1)
    return bytes(out)


def _enc_guessed_vec(items, depth):
    """元素类型未知的 vector：按元素值本身推断编码。

    ⚠️ 这是**推断**，不是配置真值。用途是让 vItems / vAllProduct 这类
       「客户端也没导出元素类型」的容器至少能带上内容。
       如果之后发现客户端读不出来，应改用 {"__raw": 权威字节}。
    推断规则（按出现顺序）：
        bytes          -> 原样写
        int/float      -> Pos(tag0)
        str            -> Str(tag0)
        dict           -> CmdIDNum 形态（iID/iNum/iParam 三字段结构）
    """
    out = bytearray()
    for it in items:
        if isinstance(it, (bytes, bytearray)):
            out += bytes(it)
        elif isinstance(it, dict):
            if "__raw" in it:
                out += bytes(it["__raw"])
            else:
                out += _enc_struct_elem("CmdIDNum", it, depth + 1)
        elif isinstance(it, str):
            out += w_str(0, it)
        elif isinstance(it, (int, float)) and not isinstance(it, bool):
            out += _enc_num(0, int(it))
        else:
            out += w_sbeg(0) + w_send(0)
    return bytes(out)


def _enc_map_body(kt, vt, pairs, depth):
    out = bytearray()
    for k, v in pairs.items():
        out += _enc_elem_guessed(kt, k, depth + 1)
        out += _enc_elem_guessed(vt, v, depth + 1)
    return bytes(out)


def _enc_elem_guessed(tc, item, depth):
    """_enc_elem + 类型未知时按值本身推断。

    ★ [阶段509 修一个潜伏 bug]
      10402 的 tag4 `mBaseIdHero` / tag5 `mHeroLock` 在 proto2.json 里
      **tc 是 null**（客户端 Lua 侧没导出这两张表的元素类型）。
      `_enc_fields` 的 tc=None 分支会走 `_enc_map_body(None, None, v)`，
      而 `_enc_elem(None, x)` 直接 `return b""` ——
      结果写出「map header + count」但**一个元素都没有**：

          proto2.enc_wrap(10402, {"mBaseIdHero": {2001: 100013}})
          -> 70 64 02 80    ← 64 = tag4 MAP, 02 = count 2, 80 = SEnd
                               两个元素全丢，解析器报「缺 SEnd」

      这条一直没暴露，是因为之前没人给 tc=None 的 map 传非空值
      （旧代码这些字段全是空容器 → 整字段省略）。
      修法：类型未知时按值推断 —— int/float → Pos(tag0)，str → Str(tag0)，
      bytes → 原样。与 `_enc_guessed_vec` 同一套规则，口径一致。
    """
    if tc is not None:
        return _enc_elem(tc, item, depth)
    if isinstance(item, (bytes, bytearray)):
        return bytes(item)
    if isinstance(item, str):
        return w_str(0, item)
    if isinstance(item, bool):
        return _enc_num(0, 1 if item else 0)
    if isinstance(item, (int, float)):
        return _enc_num(0, int(item))
    return b""


def enc(sc_id, values=None):
    """构造 SC 负载（**不含**外层 SBeg/SEnd）。"""
    sp = _doc["sc"].get(str(sc_id))
    if sp is None:
        return b""
    return _enc_fields(sp["fields"], values or {}, 1)


def enc_wrap(sc_id, values=None, sbeg=OUT_SBEG, send=OUT_SEND):
    """构造完整 SC 字节（含外层 SBeg/SEnd）—— 直接塞进 build_rsp。"""
    return w_sbeg(sbeg) + enc(sc_id, values) + w_send(send)


def enc_struct(name, values=None):
    """单独构造一个元素结构（外层再包一层 SBeg/SEnd）。"""
    return _enc_struct_body(name, values or {}, 1)


# ---------------------------------------------------------------- 自检
# 客户端 def.pack() 的**实测基准字节**（lua_probe_veclen465.lua）。
# 这几条是逐字节真值，不是推测：服务端构造包必须与它们完全一致，
# 否则客户端 Unpack 会把后续元素读错位（多元素时尤其致命）。
GOLDEN = [
    # (sc_id, values, 期望字节, 说明)
    (10602, {"vStageList": [{"iStageId": 1001002, "iScore": 3,
                             "bCanAutoChallenge": 1, "bSweepValid": 1}]},
     "7050017000aa8c3d010302010e018080", "10602 关卡列表 1 元素"),
    (10602, {"vStageList": [{"iStageId": 1001002, "iScore": 3,
                             "bCanAutoChallenge": 1, "bSweepValid": 1},
                            {"iStageId": 1001003, "iScore": 2}]},
     "7050027000aa8c3d010302010e01807000ab8c3d01028080", "10602 关卡列表 2 元素"),
    (10702, {"vReward": [{"iID": 2004, "iNum": 1}]},
     "7050017000d40f01018080", "10702 抽卡奖励 1 元素"),
    (10702, {"vReward": [{"iID": 2004, "iNum": 1}, {"iID": 2005, "iNum": 2}]},
     "7050027000d40f0101807000d50f01028080", "10702 抽卡奖励 2 元素"),
    (10606, {}, "7080", "10606 结算空对象"),
    (10606, {"iFightSceneType": 1}, "70020180", "10606 只写一个数值字段"),
]


def selftest():
    """四层自检。

    ① 表完整性：2422 个 SC 全在
    ② 空对象：与客户端 def.new()+def.pack() 的 empty_hex **逐字节一致**
    ③ 真实数据：与 lua_probe_veclen465.lua 拿到的 pack 字节**逐字节一致**
    ④ 往返：构造 → 用自己的解析器读回 → 断言字段值没丢
    """
    sys.path.insert(0, r"D:\WOR_Offline\server")
    from sdp import parse_struct, T_SBEG, T_VEC, T_MAP

    proto_all = json.load(io.open(r"D:\Yx\WOR\_docs\proto_all.json", encoding="utf-8"))
    fails = []

    # ① 覆盖
    miss = [sid for sid in proto_all if str(sid) not in _doc["sc"]]
    print("① SC 覆盖        : %d / %d%s"
          % (len(_doc["sc"]), len(proto_all),
             "" if not miss else "  缺 %s" % miss[:5]))
    if miss:
        fails.append("SC 覆盖缺 %d" % len(miss))

    # ② 空对象逐字节
    same = diff = 0
    samples = []
    for sid, sp in proto_all.items():
        eh = sp.get("empty_hex") or ""
        if not eh:
            continue
        mine = enc_wrap(sid, {}).hex()
        if mine == eh:
            same += 1
        else:
            diff += 1
            if len(samples) < 4:
                samples.append((sid, sp["name"], eh, mine))
    print("② 空对象逐字节   : %d 相同 / %d 不同（共 %d）"
          % (same, diff, same + diff))
    if diff:
        for sid, nm, a, b in samples:
            print("      [%s] %s  客户端=%s  我们=%s" % (sid, nm, a, b))
        fails.append("空对象字节不一致 %d" % diff)

    # ③ 真实数据逐字节
    print("③ 真实数据逐字节 :")
    for sc_id, vals, want, label in GOLDEN:
        got = enc_wrap(sc_id, vals).hex()
        ok = got == want
        print("      [%s] %-28s %s" % ("OK" if ok else "!!", label, "" if ok else
                                       "want=%s got=%s" % (want, got)))
        if not ok:
            fails.append("%s 字节不一致" % label)

    # ④ 往返（值必须真的落进包）
    print("④ 构造→读回      :")
    rt = [
        (10602, {"vStageList": [{"iStageId": 1001002, "iScore": 3}]},
         "vStageList", T_VEC, "iStageId", 1001002),
        (10802, {"vMail": [{"iMailId": 7, "iType": 1, "sTitle": "hello"}]},
         "vMail", T_VEC, "iMailId", 7),
        (21322, {"vEquipList": [{"iItemUid": 11, "iItemId": 2001, "iLevel": 5}]},
         "vEquipList", T_VEC, "iItemUid", 11),
        (21852, {"vArtifacts": [{"iItemUid": 12, "iItemId": 3001}]},
         "vArtifacts", T_VEC, "iItemUid", 12),
        (10502, {"vQuest": [{"iId": 3, "iState": 1}]},
         "vQuest", T_VEC, "iId", 3),
    ]
    for sc_id, vals, fname, ftyp, want_key, want_val in rt:
        full = enc_wrap(sc_id, vals)
        fs, _ = parse_struct(full)
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        flds = _doc["sc"][str(sc_id)]["fields"]
        tag = dict((f["name"], f["tag"]) for f in flds)[fname]
        node = None
        for f in top:
            if f.tag == tag and f.typ == ftyp:
                node = f
                break
        if node is None:
            print("      [!!] %-28s 未找到容器 %s tag=%d" % (sc_id, fname, tag))
            fails.append("%s 容器缺失" % sc_id)
            continue
        cnt, sub = node.value
        els = [x for x in sub if x.typ == T_SBEG]
        if not els:
            print("      [!!] %-28s 元素为空" % sc_id)
            fails.append("%s 元素为空" % sc_id)
            continue
        # 元素里按元素结构自己的 tag 找
        el_name = _doc["sc"][str(sc_id)]["fields"]
        elems = [f for f in flds if f["name"] == fname][0]["tc"][4:]
        ef = dict((f["name"], f["tag"]) for f in (_doc["struct"].get(elems) or []))
        estr = ", ".join("t%d=%r" % (x.tag, x.value) for x in els[0].value[:5])
        val = None
        if want_key in ef:
            for x in els[0].value:
                if x.tag == ef[want_key]:
                    val = x.value
        ok = (val == want_val)
        print("      [%s] %-28s cnt=%d %s | %s"
              % ("OK" if ok else "!!", sc_id, cnt,
                 "%s=%r" % (want_key, want_val), estr))
        if not ok:
            fails.append("%s 往返值不符" % sc_id)

    print()
    if fails:
        print("自检失败 %d 项: %s" % (len(fails), fails[:6]))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(selftest())
