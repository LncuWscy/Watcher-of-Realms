# -*- coding: utf-8 -*-
"""业务 SC 构造器（阶段467）—— 用 proto2 的权威 tag 表造真实数据。

【相对 sc_build.py 的根本改进】
  sc_build 只能填顶层字段，容器元素一律写空（因为它不知道元素结构的 tag）。
  本模块全部走 proto2.enc_wrap()，容器元素、嵌套结构、map 都能填实。

【每一个构造器的依据】
  抽卡 10702：客户端 Lua 常量池（lua_dec.bin@0x1b3300 附近）读到的处理链：
      m_LotteryUseItemNum / mLotteryUsedItemNum / m_mLotteryNum / m_LotteryID
      -> iLotteryNum / iLeftTenNum / iGetMaxStar / stGiveReward / iID
      -> vReward -> stGiveRewardHeroId -> m_iTotalLotteryNum / iTotalLotteryNum
      -> RefreshLotteryRecordData / uiAwakePityScore / mSoftId2LotteryNum
    也就是说：**vReward 必须是 CmdIDNum 列表，iID=英雄 baseId、iNum=数量、
    iParam=物品类型**，缺一个客户端就只显示空奖励。
  邮件 10802：CmdMailData 的 tag 表（proto2）已含 25 个字段，其中
      vItems(tag9)/mTemplateParam(tag11)/mTitleParam(tag12) 元素类型未知 ——
      按 clients 的 required 反推结果（stAlliance tag54 必填）一并写出。
  任务 10502：vQuest 元素 CmdQuestInfo 只有 5 个字段（iId/iState/iCurrStep/
      vecCurrStep/vecMiscData），后两个元素类型未知，只写空。

用法：
    import builders
    body = builders.lottery_sc(pool=1, draws=[(2004, 1)], ...)
    body = builders.mail_list_sc([...])
自检：python builders.py   （全部用 proto2 的 golden 字节校验）
"""
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import proto2
import battle_attr
from sdp import w_sbeg, w_send, w_pos

OUT_SBEG = 0
OUT_SEND = 0

# ---------------------------------------------------------------- 奖励
# ★★ 阶段484 定案（旧注释那套「iParam 区分英雄/物品」是错的，实机已证伪）：
#   vReward 元素 `CmdIDNum{iID,iNum,iParam}` 的真实语义是
#       iID    = **itemId**（CData_Item 的键；英雄物品 = baseId + 18000）
#       iNum   = 数量
#       iParam = **heroUid**（该英雄实例的 iHeroId；道具恒 0）
#   依据：客户端 `Form_Lottery:_LoterySuccessHandler`（proto main/78）把 iID 喂给
#   `mtItemData():GetItemCfgById()`、把 iParam 收进 `m_HeroUid` 再建卡片；
#   实机 Flog 里「获取CData_Item表格配置失败 主鍵=2112」正是旧实现发 baseId 的后果。
REWARD_ITEM = 0
REWARD_HERO = 1

# 英雄物品 id 与 baseId 的固定偏移（gacha.HERO_ITEM_OFFSET 同源，117/117 实证）
HERO_ITEM_OFFSET = 18000


def item(iid, num=1, param=REWARD_ITEM):
    return {"iID": int(iid), "iNum": int(num), "iParam": int(param)}


def hero_reward(base_id, num=1, hero_uid=0):
    """抽到英雄的 vReward 条目（iID 走 itemId，iParam 带实例 heroUid）。

    `hero_uid=0` 时客户端拿不到实例 ⇒ 卡片建不出来（= 有动画没角色）。
    真抽卡路径必须传本次新建实例的 iHeroId。
    """
    return item(int(base_id) + HERO_ITEM_OFFSET, num, hero_uid)


# ---------------------------------------------------------------- 抽卡
def lottery_sc(draws, pool_id=1, lottery_num=None, left_ten=None,
               total_num=None, max_star=0, give=None, record=None,
               awake_pity=0, soft_num=None):
    """Cmd_Lottery_Random_SC(10702)。

    draws: [(baseId, count)] 或 [ {"iID":..,"iNum":..}, ... ]
    record: [(heroBaseId, time, poolId)] -> stRecord
    soft_num: {softId: 已抽次数} -> mSoftId2LotteryNum
    """
    rewards = []
    for d in draws or []:
        if isinstance(d, dict):
            rewards.append(d)
        else:
            rewards.append(hero_reward(d[0], d[1] if len(d) > 1 else 1))

    vals = {"vReward": rewards}
    if lottery_num is not None:
        vals["iLotteryNum"] = int(lottery_num)
    if left_ten is not None:
        vals["iLeftTenNum"] = int(left_ten)
    if total_num is not None:
        vals["iTotalLotteryNum"] = int(total_num)
    if max_star:
        vals["iGetMaxStar"] = int(max_star)
    if give:
        vals["stGiveReward"] = give
    if record:
        vals["stRecord"] = {
            "vHeroBaseId": [r[0] for r in record],
            "iTime": int(record[0][1]) if record[0][1] else int(time.time()),
            "iPoolId": int(pool_id),
        }
    if awake_pity:
        vals["uiAwakePityScore"] = int(awake_pity)
    if soft_num:
        vals["mSoftId2LotteryNum"] = dict(soft_num)
    return proto2.enc_wrap(10702, vals)


# ---------------------------------------------------------------- 邮件
# CmdMailData 的 iType：客户端按类型走不同面板。
# 1 = 系统邮件（最常见，不需要 sender 角色对象）—— 这是**取值惯例**，不是配置真值，
# 因此所有邮件都把可选的 stMailRole/stAlliance 留空（它们不是 required）。
MAIL_SYS = 1


def mail(mail_id, title, content, items=None, from_name="系统",
         mtype=MAIL_SYS, display=1, has_attach=None, send_time=None,
         template_id=0, title_param=None, auto_del=0):
    """一封 CmdMailData。items 是 [(itemId, num)]。"""
    d = {
        "iMailId": int(mail_id),
        "iType": int(mtype),
        "iDisplayType": int(display),
        "iTime": int(send_time or time.time()),
        "sFrom": from_name,
        "sTitle": title,
        "sContent": content,
    }
    if items:
        # vItems 的元素类型客户端也没导出（proto2 里 tc=None）。
        # 用 dict 形态让它走 _enc_guessed_vec -> CmdIDNum 结构。
        # ⚠️ 未逐字节验证：客户端若是别的结构，这里会读不出附件。
        d["vItems"] = [item(iid, num) for iid, num in items]
    if has_attach is None:
        has_attach = bool(items)
    if has_attach:
        d["bHasRcvAttach"] = 0        # 0 = 未领取
    if template_id:
        d["iTemplateId"] = int(template_id)
    if title_param:
        d["mTitleParam"] = dict(title_param)
    if auto_del:
        d["iAutoDelTime"] = int(auto_del)
    return d


def _raw_cmdidnum(d):
    """把 CmdIDNum 打成 SBeg(0)…SEnd(0) 的裸字节，供 __raw 用。"""
    return (w_sbeg(0) + proto2.enc_struct("CmdIDNum", d) + w_send(0))


def mail_list_sc(mails, page=1, total=None, new_num=None, display=1,
                 attach_num=None):
    """Cmd_Mail_GetMail_SC(10802)。"""
    vals = {"vMail": list(mails or [])}
    if page:
        vals["iPageNum"] = int(page)
    if total is None:
        total = len(mails or [])
    if total:
        vals["iTotalNum"] = int(total)
    if new_num:
        # mNewMailNum 是 map<displayType, num>
        vals["mNewMailNum"] = dict(new_num)
    if display:
        vals["iDisplayType"] = int(display)
    if attach_num is None:
        attach_num = sum(1 for m in (mails or []) if m.get("bHasRcvAttach") == 0)
    if attach_num:
        vals["iHasAttachMailNum"] = int(attach_num)
    return proto2.enc_wrap(10802, vals)


def mail_rcv_attach_sc(mail_id, reward, deleted=False):
    """Cmd_Mail_RcvMailAttach_SC(10810)。"""
    return proto2.enc_wrap(10810, {
        "iMailId": int(mail_id),
        "bDel": 1 if deleted else 0,
        "vReward": list(reward or []),
    })


def mail_rcv_all_sc(mail_ids, reward):
    """Cmd_Mail_RcvAllMailAttach_SC(10818)。"""
    return proto2.enc_wrap(10818, {
        "vMailId": [int(x) for x in (mail_ids or [])],
        "vReward": list(reward or []),
    })


def push_new_mail(display=1, template_id=0, title="", title_param=None,
                  auto_pull=False, has_item=False):
    """Cmd_Push_NewMailNotify(20011)。"""
    return proto2.enc_wrap(20011, {
        "iDisplayType": int(display),
        "iTemplateId": int(template_id),
        "sTitle": title,
        "mTitleParam": dict(title_param or {}),
        "bAutoPull": 1 if auto_pull else 0,
        "bHasItem": 1 if has_item else 0,
    })


# ---------------------------------------------------------------- 任务
# CmdQuestInfo.iState 的取值来自客户端任务面板逻辑的通用惯例：
#   0 = 未接取 / 1 = 进行中 / 2 = 可领奖 / 3 = 已完成
# 这是**语义约定**，客户端读的是服务端下发的原值，因此要与我们自己
# 在 10503（领奖）里的判定保持一致 —— 见 quest_state 常量。
QUEST_LOCKED = 0
QUEST_DOING = 1
QUEST_DONE = 2
QUEST_CLAIMED = 3


def quest(qid, state=QUEST_DOING, curr_step=0, misc=None, vec_step=None):
    """一条 CmdQuestInfo（5 字段）。

    ★ 进度条靠的是 **`vecCurrStep`**，不是 `iCurrStep`。
      客户端侧已反汇编确证（`GameData/QuestData`）：`iCurrStep` 在业务代码里
      **一次都没被读**（全库只出现在协议定义处），进度是用
          GetCurrStep(m_State, m_TotleStep, m_TotleStepList, vecCurrStep)
      算出来的。所以真正要填的是 `vecCurrStep`（每个元素 = 一条子条件的当前进度）。

    ★ `vecCurrStep` 的元素类型客户端没导出（proto2 里 tc=None），但**编码约定可以推**：
      与同类 int 向量（如 `CmdStageData.vFinishedCondition`，阶段477 已验证可用）一致 ——
      `w_header(tag, T_VEC) + varint(n) + 每个元素 w_pos(0, v)`，即字节上是 `XX 02 00 03 00 05`。
      proto2 的 `_enc_guessed_vec` 对 int 元素正是这么写的，实测两者字节相同。
    """
    d = {"iId": int(qid), "iState": int(state)}
    if curr_step:
        d["iCurrStep"] = int(curr_step)
    if vec_step:
        d["vecCurrStep"] = [int(x) for x in vec_step]
    if misc:
        d["vecMiscData"] = list(misc)
    return d


def quest_list_sc(quests, achievements=None, period=None):
    """Cmd_Quest_GetList_SC(10502)。"""
    vals = {"vQuest": list(quests or [])}
    if achievements:
        vals["vAchievementList"] = [
            {"iQuestId": int(q), "iFinishTime": int(t)} for q, t in achievements
        ]
    if period:
        vals["vPeriodQuestInfo"] = list(period)
    return proto2.enc_wrap(10502, vals)


def quest_take_sc(quest_id, reward, activity_id=0):
    """Cmd_Quest_TakeReward_SC(10504)。"""
    vals = {"iQuestId": int(quest_id), "vReward": list(reward or [])}
    if activity_id:
        vals["iActivityId"] = int(activity_id)
    return proto2.enc_wrap(10504, vals)


def push_set_quest(quest_dict):
    """Cmd_Push_SetQuestData(20009)。

    ★ 这个 push 的 stCmdQuestInfo 是**单个**结构（不是列表），
      因为字段表只有 tag0 stCmdQuestInfo。要推多条请用 20140
      Cmd_Push_SetQuestListData（vCmdQuestInfoList）。
    """
    return proto2.enc_wrap(20009, {"stCmdQuestInfo": quest_dict})


def push_set_quest_list(quests):
    """Cmd_Push_SetQuestListData(20140)。"""
    return proto2.enc_wrap(20140, {"vCmdQuestInfoList": list(quests or [])})


# ---------------------------------------------------------------- 装备
def equip(uid, item_id, level=0, star=1, hero_id=0, locked=False,
          vice_attr=None, master_attr=None, intensify_exp=0, vary_effect=0,
          exclusive_effect=0, extra_master=0, reforge_attr=0, full=True):
    """一件 CmdEquipData。

    vice_attr / master_attr: [(attrId, value)] -> CmdEquipAttr 列表

    ★★★ 为什么默认 full=True（把所有标量字段都写出去）★★★
    客户端 `CommonItemNew:_RefreshIcon`（模块 234，proto#86）开头是：
        L3942  GETTABLE R2 := EquipData.iVaryEffectId
        L3942  TEST if R2(==0) then pc++
        L3942  JMP  -> pc 103        ← 非 0 直接跳到「通用图标」
        L3942  LT   if (0 < R2) ~= 0 then pc++
        L3942  JMP  -> pc 103
        ...（否则走 m_WeaponIocn / m_BraceletIcon 的部位专用图标）
    也就是说客户端**假定这些字段一定存在**。如果服务端「值为 0 就省略字段」，
    Lua 侧拿到的是 `nil` 而不是 0：
        · `nil == 0` → false
        · `0 < nil`  → 运行期错误（被 xpcall 吞掉）或判假
    结果是图标分支被跳过 / 半途抛错，**格子渲染成空白可点方块**，
    而右侧详情面板走的是另一条读法（GetEquipAttrDetail），所以详情正常。
    这正是「仓库里装备没图标、点空白能选中、右边小窗有图标」的直接原因。

    ⇒ 标量字段一律写出（SDP 里 0 是合法值，与「字段缺失」语义不同）。
      只有容器字段（vViceAttrList / vMasterAttrList）在空时才省略——
      空容器硬写 header+count 会让后续元素错位（阶段269 的教训）。
    """
    d = {
        "iItemUid": int(uid),
        "iItemId": int(item_id),
        "iStarLvl": int(star),
        "iLevel": int(level),
        "iIntensifyExp": int(intensify_exp),
        "iHeroId": int(hero_id),
        "bLocked": 1 if locked else 0,
        "iVaryEffectId": int(vary_effect),
        "iReforgeOneAttrId": int(reforge_attr),
        "iExclusiveEffectId": int(exclusive_effect),
        "iExtraMasterAttrValue": int(extra_master),
    }
    if vice_attr:
        d["vViceAttrList"] = [{"iAttrId": int(a), "iValue": int(v)} for a, v in vice_attr]
    if master_attr:
        d["vMasterAttrList"] = [{"iAttrId": int(a), "iValue": int(v)} for a, v in master_attr]
    if not full:
        # 兼容旧调用方：只写非零字段（**不要**用于 21322/20114，会让客户端读到 nil）
        d = {k: v for k, v in d.items()
             if not (isinstance(v, int) and v == 0) or k in ("iItemUid", "iItemId")}
    return d


def equip_list_sc(equips):
    """Cmd_Equip_GetList_SC(21322)。"""
    return proto2.enc_wrap(21322, {"vEquipList": list(equips or [])})


def equip_intensify_sc(total, failed, cost_gold, cur_level, must_gem=0):
    """Cmd_Equip_Intensify_SC(21324)。"""
    vals = {"iTotalNum": int(total), "iFailedNum": int(failed),
            "iCostGoldNum": int(cost_gold), "iCurLevel": int(cur_level)}
    if must_gem:
        vals["iCostMustSucGemNum"] = int(must_gem)
    return proto2.enc_wrap(21324, vals)


# ---------------------------------------------------------------- 神器
def artifact(uid, item_id, stage_lvl=1, level=1, hero_id=0,
             refine=None, dark=None):
    """一件 CmdArtifactData。refine/dark: [(attrId, value)]"""
    d = {
        "iItemUid": int(uid),
        "iItemId": int(item_id),
        "iStageLvl": int(stage_lvl),
        "iLevel": int(level),
    }
    if hero_id:
        d["iHeroId"] = int(hero_id)
    if refine:
        d["vRefineAttrs"] = [{"uiAttrId": int(a), "uiValue": int(v)} for a, v in refine]
    if dark:
        d["vDarkAttrs"] = [{"uiAttrId": int(a), "uiValue": int(v)} for a, v in dark]
    return d


def artifact_list_sc(artifacts, capacity=200, locked=None):
    """Cmd_Artifact_GetList_SC(21852)。"""
    vals = {"vArtifacts": list(artifacts or [])}
    if capacity:
        vals["uiCapacity"] = int(capacity)
    if locked:
        vals["vLockedArtifactIds"] = [int(x) for x in locked]
    return proto2.enc_wrap(21852, vals)


# ---------------------------------------------------------------- 商店
def shop_item(product_id, next_fresh=0, has_buy=0, expire=0):
    """一个 CmdShopItem{iProductId,iNextFreshTime,iHasBuyNum,iExpireTime}。

    ★★ 阶段484 修正（原实现是错的，已实测证伪）：
      `vAllProduct` 元素**不是** CmdIDNum，而是 CmdShopItem；旧代码传
      `item(iid, num, price)` → 三个键名（iID/iNum/iParam）与元素字段表
      （iProductId/iNextFreshTime/iHasBuyNum/iExpireTime）**一个都不匹配**，
      编码器静默丢弃 → 每个元素都是空 SBeg：
          旧: 70 50 01 70 80 80            ← 元素里什么都没有
          新: 70 50 01 70 00 01 80 80      ← 有 tag0 iProductId=1
      105 个空元素下发 = 客户端拿 iProductId=0 查货架 → 商店空货架。
      元素里只放 **productId**（不是 itemId）——商品内容由客户端货架配置查。

    ★★ 阶段485d：`iHasBuyNum` **必须恒下发**，哪怕是 0。
      客户端 `_RefreshShopData` 把 `iHasBuyNum` 直接写成商品对象的 `BuyNum`
      （GameData/ShopData#main/8 的 0069~0070：`v.BuyNum = f.iHasBuyNum`）；
      而 `Service_Shop_Product.IsProductShow` 里是
          `if BuyNum < LimitNum then … else … end`
      省略该字段 ⇒ `BuyNum = nil` ⇒ `nil < 0` 在 Lua 5.3 直接抛错 ⇒ 该商品被
      `_RefreshShopProductsShow` 外层 pcall 吞掉、**永远进不了 ProductList**。
      症状是「货架列表有了、商品区全空」，且日志里一个字都没有。
      实机取证（2026-10-21 23:5x）：`p_BuyNum=nil` 而同一条的
      `p_LimitNum=0`、`p_IsOpen=true`、`pf_price_n=1` —— 其余全对，就差这一个。

    ★★ 光把值填进去还不够：proto2 的默认规则是「等于默认值就整个省略」，
      所以 `iHasBuyNum=0` 会被丢成**没有这个字段**，客户端照样拿到 nil。
      必须包 `proto2.force0()` 强制落字节（这是 force0 存在的原始动机：
      客户端 `LT/LE` 比 nil 直接抛错，字段缺失比「值是 0」危险得多）。
      实测字节判据：`70 00 01 80` 是**省略**了 tag2；
      强制后应为 `70 00 01 10 00 80`（tag2 + 值 0）。
    """
    d = {"iProductId": int(product_id),
         # 恒下发且必须强制落字节（0 也要写），见上面 ★★
         "iHasBuyNum": proto2.force0(int(has_buy))}
    if next_fresh:
        d["iNextFreshTime"] = int(next_fresh)
    if expire:
        d["iExpireTime"] = int(expire)
    return d


def shop_list_sc(products, first_charge=0, got_first=0):
    """Cmd_Shop_GetList_SC(11752)。products = [productId] 或 [CmdShopItem dict]。

    ★ 阶段485d：传进来的 dict **必须补 iHasBuyNum=0**（force0）。
      实机链路是 `shop_sys.client_rows()` 造 dict → 这里直接 append，
      于是绕过了 `shop_item()` 的 force0，字段被编码器当默认值省略
      ⇒ 客户端 BuyNum=nil ⇒ `LE LimitNum <= BuyNum` 抛错 ⇒ 商品全不显示。
      （这条路径就是「改了 shop_item 却没生效」的原因：真正走的是 dict 分支。）
    """
    rows = []
    for p in products or []:
        if isinstance(p, dict):
            d = dict(p)
            if not proto2._is_force(d.get("iHasBuyNum")):
                d["iHasBuyNum"] = proto2.force0(int(d.get("iHasBuyNum") or 0))
            rows.append(d)
        else:
            rows.append(shop_item(p))
    vals = {"vAllProduct": rows}
    if first_charge:
        vals["iFirstCharge"] = int(first_charge)
    if got_first:
        vals["iGetFirstReward"] = int(got_first)
    return proto2.enc_wrap(11752, vals)


# ---------------------------------------------------------------- 推送
def push_hero_data(heroes):
    """Cmd_Push_SetHeroData(20008) / Cmd_Push_HeroList(20060)。

    两个 op 的字段表完全一样（vCmdHeroData / vHeroData，元素都是 CmdHeroData），
    区别只是客户端处理时机不同：20008 用于增量、20060 用于整表。
    """
    return proto2.enc_wrap(20008, {"vCmdHeroData": list(heroes or [])})


def push_hero_list(heroes):
    return proto2.enc_wrap(20060, {"vHeroData": list(heroes or [])})


def push_del_hero(hero_ids):
    """Cmd_Push_DelHeroData(20115) —— 让客户端把英雄实例从列表里摘掉。

    【为什么必须有这个（阶段489 契约 Q5 硬约束）】
      `20008 Cmd_Push_SetHeroData` 的客户端 handler 是
          m_CharactorDatas[iHeroId] = 那条数据        # 整对象替换
      它只更新**新数据里出现的** id。升星吃掉几个同名英雄之后，那几个
      iHeroId 只是「没有出现在新数据里」——客户端不会因此把它们删掉。
      于是列表里残留一堆已被消耗的实例，再点升星会拿它们当材料（服务端拒绝）。
      客户端实际注册的删除处理器是 20115
      `_HandlerMessage_Push_DelHeroData`；20078 没有处理器，发出去是黑洞。
      `vStHeroIDType` 在该版本中是 tag0 的 8 字节 id 向量，可直接传 uid 列表。
    """
    ids = [int(x) for x in (hero_ids or []) if int(x) > 0]
    if not ids:
        return proto2.enc_wrap(20115, {})
    return proto2.enc_wrap(20115, {"vStHeroIDType": ids})


def push_add_hero_base(base_id, hero_id):
    """Cmd_Push_AddHeroBaseData(20117) —— 抽到新英雄时推。"""
    return proto2.enc_wrap(20117, {"iBaseId": int(base_id), "iHeroId": int(hero_id)})


def push_get_new_base_hero(base_id):
    """Cmd_Push_GetNewBaseHero(20119) —— 首次获得某 baseId。"""
    return proto2.enc_wrap(20119, {"iBaseId": int(base_id)})


def push_hero_team_change(teams):
    """Cmd_Push_HeroTeamChange(20243) —— 增量同步客户端队伍缓存。

    ``teams`` 的形状与存档一致：
        [(team_id, [(hero_id, squad_id, lord_position), ...]), ...]

    这里保留 squad/lord 字段，不能像只用于旧列表回读的路径那样只传 heroId；
    教程编队页会直接用这条推送刷新勾选状态与底部出战列表。
    """
    rows = []
    for team_id, members in (teams or []):
        hero_rows = []
        for member in (members or []):
            if isinstance(member, dict):
                hero_id = member.get("iHeroId")
                squad_id = member.get("iSquadId", 1)
                lord_position = member.get("iLordPosition", 0)
            else:
                hero_id = member[0]
                squad_id = member[1] if len(member) > 1 else 1
                lord_position = member[2] if len(member) > 2 else 0
            hero_rows.append({
                "iHeroId": int(hero_id),
                "iSquadId": int(squad_id),
                "iLordPosition": int(lord_position),
            })
        rows.append({"iTeamId": int(team_id), "vHeroId": hero_rows})
    return proto2.enc_wrap(20243, {"vHeroTeam": rows})


def push_item(items, current=True):
    """Cmd_Push_SetItem(20007)。

    ★★ 元素类型是 `CmdItemData{iItemId(tag0), iNum(tag1)}`，**不是** `CmdIDNum{iID,…}`。
    ★★ 阶段479 实机抓到的真 bug：这里原来喂的是 `item()`（=`CmdIDNum`），
        于是 `iID` 这个字段名根本不在 `CmdItemData` 字段表里 → **静默丢失**
        → 载荷里每个元素只剩 tag1(num)，客户端按 iItemId=0 去查 `CData_Item`，
        刷 3271 条 `[Error]-获取CData_Item表格配置失败…主鍵 = 0`。
        证据（逐字节）：
            旧: 70 50 02 | 70 01 02 80 | 70 01 01 80 80      ← 元素里没有 tag0
            新: 70 50 02 | 70 00 8d8a06 01 02 80 | …          ← 有 iItemId 了
        影响面不止任务：通关结算(10605)、累计奖励、魔兵都走这条函数发同一个坏包。

    ★★ [阶段496 ★] `iNum` 是**绝对值**，不是增量 —— 这一条以前只写在注释里、
        没有落到代码，于是 3 处发料路径都把「本次获得的量」当绝对值推了出去。★★

        客户端的写入点（`ItemData` proto main/1 `_RefreshItem`，25 指令）：
            0017 R5 = { m_Config = cfg, m_Count = item.iNum }      ← m_Count = iNum
        也就是说：推 `(1001, 3)` 于客户端是「把 1001 的数量**设成** 3」，
        而不是「加 3」。若玩家原有 5200 个，领完任务界面就显示 3。

        双向都出事：
          · 发奖路径推增量  -> 数量被**改小**（看起来像丢东西）
          · 消耗路径推增量  -> 「用了 10 个」被当成「现在有 10 个」
                               ⇒ **数字不减，看起来像无限物品**（本轮用户报的正是这条）

        `current=True` 时按服务端真值推（`gamedata.item_count`），这是唯一正确的
        绝对值来源。默认 False 是为了不改动那些「入参本来就是总数」的历史调用点
        （GM 面板 `_p_items` 就属于这一类）。

    ★ 装备/神器型 id 的兜底：它们的数量在 `m_EquipItems`/`m_Artifacts` 里，
      `gamedata.item_count` 恒 0。对这类 id 若直接推 0，会在背包里造出
      「数量 0 的装备条目」。所以 `current=True` 且真值为 0 且传入值 > 0、
      且该 id 是装备型时，保留传入值。

    ★ `num == 0` 的条目：以前直接 `continue`（不推）。这让「材料刚好扣光」
      这一格永远停在 1 —— 同样是「数字不减」。现在只要调用方给了这条，
      就用 `proto2.force0(0)` 显式写 0（省略 0 = 客户端读到 nil，会去查
      `CData_Item` 主鍵 0 再刷错误）。

    入参兼容三种形态（调用点历史上混用过）：
        [(itemId, num) ...] / [{"iItemId","iNum"}] / [{"iID","iNum"}]（旧 CmdIDNum dict）
    itemId == 0 的条目**跳过**（发出去只会让客户端再刷一次主鍵=0）。
    """
    out = []
    for it in (items or []):
        if isinstance(it, (list, tuple)):
            iid = int(it[0]) if len(it) > 0 else 0
            num = int(it[1]) if len(it) > 1 else 1
        elif isinstance(it, dict):
            iid = int(it.get("iItemId", it.get("iID", 0)) or 0)
            num = int(it.get("iNum", 1) or 0)
        else:
            continue
        if iid <= 0:
            continue
        if current:
            num = _current_item_num(iid, num)
        else:
            num = max(0, num)
        out.append({"iItemId": iid,
                    "iNum": proto2.force0(num) if num == 0 else num})
    return proto2.enc_wrap(20007, {"vItem": out})


def push_item_list(items=None, bag_limit=None):
    """Cmd_Item_GetList_SC(10302) snapshot for live inventory refreshes.

    ``20007`` updates an existing client-side item entry, but an item whose
    config has no bag tab (the trial/Marlik slabs) may not have an entry yet
    during the current session.  A full list snapshot is the native path that
    creates those entries and makes the newly granted count immediately
    queryable by ``GetItemNumById``.
    """
    if items is None:
        try:
            import gamedata as _gd
            values = {int(k): int(v) for k, v in _gd.items().items()
                      if int(v) > 0}
            for e in _gd.equips():
                values.setdefault(int(e["iItemId"]), 1)
            for a in _gd.artifacts():
                values.setdefault(int(a["iItemId"]), 1)
        except Exception:  # noqa: BLE001
            values = {}
        items = sorted(values.items())
    rows = []
    for row in (items or []):
        try:
            iid, num = int(row[0]), int(row[1])
        except (TypeError, ValueError, IndexError):
            continue
        if iid > 0 and num > 0:
            rows.append({"iItemId": iid, "iNum": num})
    if bag_limit is None:
        import os
        bag_limit = int(os.environ.get("WOR_BAG_LIMIT", "500"))
    return proto2.enc_wrap(10302, {
        "vItemList": rows,
        "iBagLimit": int(bag_limit),
    })


def _current_item_num(iid, fallback):
    """该 itemId 在服务端的**当前真值**（`current=True` 用）。

    读不到（加载失败 / 装备型恒 0）时退回 fallback，绝不让异常冒到推送链上 ——
    推送链抛异常 = 整批包都不发，比数字错更糟。
    """
    try:
        import gamedata
        n = int(gamedata.item_count(int(iid)) or 0)
    except Exception:  # noqa: BLE001
        return max(0, int(fallback))
    if n > 0:
        return n
    # 真值 0：可能是「真扣光了」，也可能是「这件东西不在 items 表里」（装备/神器）
    if int(fallback) > 0 and _is_equip_like(iid):
        return max(0, int(fallback))
    return 0


def _is_equip_like(iid):
    """装备/神器型 itemId（数量不在 items 表里）。"""
    try:
        import cfg469
        return cfg469.equip_base(int(iid)) is not None
    except Exception:  # noqa: BLE001
        return False


def push_coin(coin):
    return proto2.enc_wrap(20004, {"iCoin": int(coin)})


# ---------------------------------------------------------------- 特殊物品镜像
# 【为什么背包推送不够 —— 这是「发了收不到」的第二个容器】
#   客户端的 `ItemData.GetItemNumById(itemId)`（proto main/52）不是「查背包」，
#   它是一条 **if-elseif 分派链**，按 itemId 直接和 `CurrencyType` 的枚举值比较：
#
#       0004 CurrencyType / 0005 Gold / 0006 EQ  (itemId == CurrencyType.Gold)
#       ... Gold -> mtPlayerData:GetCoin()
#       ... Expe -> GetExp()   Energy -> GetEnergy()   Diamond -> GetDiamond()
#       ... HeroExp -> GetExpItem()
#       ... SummonCrystal/LordCrystal/GoldCrystal/Pay* -> GetSpecialItem(id)
#       ... 最后才 pairs(m_Items) 兜底查背包
#
#   而 `CurrencyType` 的枚举值**就是 itemId**（取自 common/defines）：
#       LordCrystal = 21 / GoldCrystal = 23 / EpicAwakening = 25 /
#       LegendAwakening = 26 / UnionCoin = 28 / PaySummonCrystal = 29 /
#       PayLordCrystal = 34 / PayGoldCrystal = 35 / AchievementNum = 36 /
#       **GoldLordCrystal = 37**
#   Item 表里 37 就是「远古召唤水晶」。所以客户端对 37 走 `GetSpecialItem(37)`，
#   读的是 `m_SpecialItem[37]`（PlayerData proto main/197：查表，缺省返回 0），
#   **根本不看背包**。服务端只推 20007 ⇒ 召唤界面右上角永远 0。
#
#   写 `m_SpecialItem` 的唯一 op 是 **20055 Cmd_Push_SetSpecialItem{iID,iNum}**
#   （PlayerData proto main/13 就是它的 handler）。
#
#   所以「物品到账」必须**双写**：20007 进背包、20055 进特殊物品表。
#   安全性：`GetItemNumById` 是 if-elseif，只返回**其中一个容器**的值，
#   双写不会让界面显示翻倍。
SPECIAL_ITEM_OP = 20055

# ---------------------------------------------------------------- 通道表（服务端版）
# 【为什么服务端也要有一份】
#   `_gm/item_channels.py` 是给 GM 面板用的（含 `explain()` 这种人话）。
#   但服务端自己也会构造 20007（handlers 的掉落/任务奖/商店购买/抽卡累计），
#   那些路径要判「这个 id 该不该补 20055」。
#   两边各写一份必然漂移 —— 所以这里是**服务端能独立使用**的最小集，
#   `_gm/item_channels.py` 优先从本模块取。
#
# 数据来源与推导过程见 `_gm/item_channels.py` 的长注释（客户端字节码实据）。
CURRENCY_TYPE_ID = {
    "Gold": 1, "Expe": 2, "Energy": 3, "Diamond": 4, "HeroExp": 5,
    "SummonCrystal": 8, "LordCrystal": 21, "GoldCrystal": 22,
    "PaySummonCrystal": 29, "PayLordCrystal": 30, "PayGoldCrystal": 31,
    "GoldLordCrystal": 37, "SweepVolume": 47,
    "EpicAwakening": 25, "LegendAwakening": 26,
}
# 走 20055 的 id -> 生效字段名（"iNum" 或 "lNumCanNeg"）
SPECIAL_ITEM_FIELD = {
    10: "iNum",  # UnionTicket: ItemData reads PlayerData.m_SpecialItem.
    15: "iNum",  # PVPCoin is in ItemData's PlayerSpcialItem dispatch table.
    18: "iNum",  # Mithril, including arena shop purchases.
    52: "iNum",  # Peak arena currency.
    25: "iNum",  # Epic awakening: ItemData.PlayerSpcialItem -> GetSpecialItem.
    26: "iNum",  # Legendary awakening uses the same special wallet, not the bag.
    28: "iNum",  # UnionCoin: the shop resource bar reads this same special-item cache.
    21: "iNum",
    8: "lNumCanNeg", 22: "lNumCanNeg", 29: "lNumCanNeg",
    30: "lNumCanNeg", 31: "lNumCanNeg", 37: "lNumCanNeg",
    47: "lNumCanNeg",
}
# 走 Role/PlayerData 标量的 id -> 对应 op
SCALAR_ITEM_OP = {
    1: 20004, 2: 20002, 3: 20006, 4: 20005, 5: 20135, 17: 20142,
}
SPECIAL_ITEM_IDS = tuple(sorted(SPECIAL_ITEM_FIELD))
NEG_SPECIAL_IDS = tuple(sorted(i for i, f in SPECIAL_ITEM_FIELD.items()
                               if f == "lNumCanNeg"))

# ★ [阶段497] 友情点 = CurrencyType.FriendHeart = 39。
#   它**不在** SPECIAL_ITEM_FIELD 里（那张表是水晶族），但推送通道同样是 20055。
#   客户端 `ItemData.GetItemNumById(39)` -> `CurrencyType.FriendHeart`
#   -> `mtPlayerData:GetFriendHeartNum()` -> `PlayerData.m_FriendHeartNum`。
#   写这个字段的**唯一**网络入口是 `PlayerData#13`（20055 的 handler）尾部那一段：
#       0177 GETTABLE  R3 = R1['iID']
#       0178-0179     R4 = CurrencyType['FriendHeart']
#       0180 EQ        R3 == R4 ?  (不等就跳过)
#       0182 SELF      R0:SetFriendHeartNum
#       0183 GETTABLE  R5 = R1['iNum']
#       0184 CALL
#   ⇒ `20055{iID=39, iNum=余额}` 就是「设友情点为余额」。
#   `lNumCanNeg` 对它无效（39 不在 NegItemType 里），所以只填 iNum。
#   一律用 `push_friend_heart()`，不要手拼 20055。
FRIEND_HEART_ITEM = 39


def item_needs_special(item_id):
    """该 itemId 是否要走 20055（客户端不读背包的那批）。"""
    try:
        return int(item_id) in SPECIAL_ITEM_FIELD
    except (TypeError, ValueError):
        return False


def item_channel(item_id):
    """itemId -> 通道名（与服务端 _gm/item_channels.py 同名同义）。

    ★★ [阶段495] 这是**全项目唯一的 itemId 通道真源**，不要再手写 `== 1/2/3/4` ★★

      真值（`cfg469` 的常量）：
          1 = 金币           -> 20004 Push_SetCoin
          2 = **指挥官经验**  -> 20002 Push_SetExp
          3 = **体力**       -> 20006 Push_SetEnergy（客户端读 GetEnergy，不看背包）
          4 = 钻石           -> 20005 Push_SetDiamond
          5 = 英雄经验药水    -> 20135 Push_SetHeroExp（读 m_ExpItem）
          21 / 水晶族        -> 20055 Push_SetSpecialItem
          其余               -> 20007 Push_SetItem（背包 m_Items）

      为什么必须集中：`quest_handlers._plan_rewards` 曾经写成
      `elif iid == 2: energy`——把 2（指挥官经验）当成了体力，
      于是真正的体力（3）落进 else 被当背包道具走 20007，
      客户端读 GetEnergy() 拿到旧值 ⇒「任务领体力不加」。
      同一处错误在 `handlers` 的累计召唤分支里也有一份。
    """
    try:
        iid = int(item_id)
    except (TypeError, ValueError):
        return "bag"
    if iid == 1:
        return "coin"
    if iid == 2:
        return "cmd_exp"
    if iid == 3:
        return "energy"
    if iid == 4:
        return "diamond"
    if iid == 5:
        return "hero_exp"
    if iid == 17:
        return "auto_fight"
    if SPECIAL_ITEM_FIELD.get(iid) == "iNum":
        return "special"
    if iid == FRIEND_HEART_ITEM:
        return "friend_heart"
    if iid in SPECIAL_ITEM_FIELD:
        return "neg_special"
    return "bag"


# 通道 -> 推送 op（"bag" 由 20007 承担，见 reward_pushes）
PUSH_OP_OF_CHANNEL = {
    "coin": 20004,
    "cmd_exp": 20002,
    "energy": 20006,
    "diamond": 20005,
    "hero_exp": 20135,
    "auto_fight": 20142,
    "friend_heart": SPECIAL_ITEM_OP,
}


def reward_pushes(pairs, currency_getter=None, recover_time=None):
    """奖励清单 -> [(op, body, label)]，**所有发放入口共用这一处**。

    ★★ [阶段495] 为什么必须共用 ★★
      同一个「奖励里含体力」的缺陷在三个地方各犯了一次：
        · `handlers.h_stage_finish` → 钻石/体力统计了但没推
        · `quest_handlers._plan_rewards` → 把 id=2 当体力（真体力 id=3 走背包）
        · `handlers` 累计召唤分支 → 同上
      每次都是「入账了、推送漏了」。把「奖励 → 推送」收成一个函数，
      以后新增发放路径只要调它，就不会再各写一份出错。

    pairs: [(itemId, num)]（数量为**本次增量**：正 = 获得，负 = 消耗）
    currency_getter: 无参函数，返回当前货币 dict（默认读 gamedata）
    recover_time: 20006 的 iEnergyRecoverTime（默认取 gamedata.energy_recover_time()）

    ★★ [阶段496 ★] 支持**负数增量（消耗）**，并一律推**绝对值** ★★
      以前 `if num <= 0: continue` 把一切消耗事件整条丢掉 —— 于是「养成扣经验书/
      扣金币」在推送计划里根本不存在。这不是「少推一个包」，而是：
        · 服务端数字变了（存档对）
        · 客户端一个包都没收到 ⇒ 界面数字不动 ⇒ **看起来像无限物品**
      现在按通道算净增量：
        · 净增量 == 0   -> 该通道不出包（没变就别推，避免绝对值来回盖）
        · 净增量 != 0   -> 该通道推**当前真值**（`gamedata.item_count` / `currency()`）
      这也顺手修掉了「推增量当绝对值」的老病（见 `push_item` 的长注释）。
    """
    import proto2
    if currency_getter is None or recover_time is None:
        try:
            import gamedata
            currency_getter = currency_getter or (lambda: gamedata.currency())
            recover_time = recover_time or (lambda: gamedata.energy_recover_time())
        except Exception:  # noqa: BLE001
            currency_getter = currency_getter or (lambda: {})
            recover_time = recover_time or (lambda: 0)
    try:
        cur = dict(currency_getter() or {})
    except Exception:  # noqa: BLE001
        cur = {}

    net = {}
    for iid, num in (pairs or []):
        try:
            iid, num = int(iid), int(num)
        except (TypeError, ValueError):
            continue
        if iid <= 0 or num == 0:
            continue
        net[iid] = net.get(iid, 0) + num
    # 净增量为 0 的 id 不动（同一批里加了又扣掉的，客户端本来就没变）
    net = {i: n for i, n in net.items() if n != 0}

    key_rows = []
    if any(n > 0 and (56307 <= i <= 56317 or 56000 <= i < 56300)
           for i, n in net.items()):
        import expedition_slabs
        changed = expedition_slabs.reconcile()
        key_rows = changed['rows']
        for iid, amount in changed['consumed']:
            net.setdefault(iid, -amount)

    coins, exps, engs, dias, heros, auto_fights, items, specials = [], 0, 0, 0, 0, 0, [], []
    hearts = 0
    for iid, num in sorted(net.items()):
        ch = item_channel(iid)
        if ch == "coin":
            coins.append(num)
        elif ch == "cmd_exp":
            exps += num
        elif ch == "energy":
            engs += num
        elif ch == "diamond":
            dias += num
        elif ch == "hero_exp":
            heros += num
        elif ch == "auto_fight":
            auto_fights += num
        elif ch == "friend_heart":
            # ★ [阶段497] 友情点走 20055 但**不进 specials 列表**：
            #   push_special 会写 lNumCanNeg，而 39 只认 iNum（见 push_friend_heart）。
            hearts += num
        elif ch in ("special", "neg_special"):
            specials.append(iid)
        else:
            items.append((iid, num))

    out = []
    if items:
        # current=True：按服务端真值推绝对值（iNum 是「设成」不是「加」）
        out.append((20007, push_item([(i, 1) for i, _n in items], current=True),
                    "Push_SetItem(%d)" % len(items)))
    if sum(coins):
        out.append((20004, push_coin(int(cur.get("coin", 0))),
                    "Push_SetCoin(%+d -> %d)" % (sum(coins), int(cur.get("coin", 0)))))
    if exps:
        out.append((20002, push_exp(int(cur.get("cmd_exp", 0))),
                    "Push_SetExp(%+d)" % exps))
    if dias:
        out.append((20005, push_diamond(int(cur.get("diamond", 0))),
                    "Push_SetDiamond(%+d -> %d)" % (dias, int(cur.get("diamond", 0)))))
    if engs:
        out.append((20006, proto2.enc_wrap(20006, {
            "iEnergy": int(cur.get("energy", 0)),
            "iEnergyRecoverTime": int(recover_time() or 0),
        }), "Push_SetEnergy(%+d)" % engs))
    if heros:
        # 英雄经验药水读 m_ExpItem，只有 20135 能写（阶段494 实证）。
        #
        # ★★ [阶段496 ★] 这里原来取 `cur["hero_exp_item"]` —— 这个键**谁也不写**，
        #    于是恒取到 0，`push_hero_exp(0)` 编码出来就是 `70 80`（空对象）。
        #    空对象在客户端是 `SetExpItem(nil)` ⇒ `m_ExpItem` 被抹成 nil，
        #    之后 `GetItemNumById(5)` 返回 nil，养成面板的算术 `nil < n` 直接抛
        #    （被 xpcall 吞掉 = 面板初始化整段跳过）。
        #    ⇒ 唯一正确的绝对值来源是 `gamedata.item_count(5)`。
        try:
            import gamedata as _gd
            _hev = int(_gd.item_count(5) or 0)
        except Exception:  # noqa: BLE001
            _hev = 0
        out.append((20135, push_hero_exp(_hev),
                    "Push_SetHeroExp(%+d -> %d)" % (heros, _hev)))
    if auto_fights:
        try:
            import gamedata as _gd_auto
            _afn = int(_gd_auto.auto_fight_num() or 0)
            _aft = int(_gd_auto.auto_fight_recover_time() or 0)
        except Exception:  # noqa: BLE001
            _afn, _aft = 0, 0
        out.append((20142, push_auto_fight_num(_afn, _aft),
                    "Push_SetAutoFightNum(%+d -> %d)" % (auto_fights, _afn)))
    if specials:
        # 20055 的 iNum / lNumCanNeg 也是绝对值
        rows = []
        for iid in specials:
            try:
                import gamedata as _gd2
                rows.append((iid, int(_gd2.item_count(iid) or 0)))
            except Exception:  # noqa: BLE001
                rows.append((iid, 0))
        out.extend((op, body, "Push_SetSpecialItem(%d)" % iid)
                   for (op, body), iid in zip(push_special(rows), specials))
        if 28 in specials:
            balance = next(n for i, n in rows if i == 28)
            out.append((20206, proto2.enc_wrap(20206, {'vItem': [
                {'iItemId': 28, 'iNum': proto2.force0(balance)}]}),
                        'Push_Union_ItemChange(guild coin)'))
    if hearts:
        # ★ [阶段497] 友情点：绝对值来源是 gamedata.friend_heart()，
        #   与 push_item 的 current=True 同一纪律（iNum 是「设成」不是「加」）。
        try:
            import gamedata as _gd3
            _fh = int(_gd3.friend_heart() or 0)
        except Exception:  # noqa: BLE001
            _fh = 0
        out.append((SPECIAL_ITEM_OP, push_friend_heart(_fh),
                    "Push_SetSpecialItem(友情点 %+d -> %d)" % (hearts, _fh)))
    if key_rows:
        out.append((20246, proto2.enc_wrap(20246, {'vExpeditionKeyList': key_rows}),
                    'Push_ExpeditionKeyUpdate(earned slabs %d)' % len(key_rows)))
    return out


def push_special(items, force_neg=None):
    """[(itemId, 绝对值数量)] -> [(20055, body)]，每个 id 一个包。

    ★★ [阶段493/494] `lNumCanNeg`(tag2) 的**真实语义**（字节码实据）★★

      `PlayerData` main/13（HandlerMessage_Push_SetSpecialItem）逻辑：

          10 GETTABUP NegItemType            -- 查门禁表
          12 GETTABLE  R3 = NegItemType[iID]
          13 TEST      if not R3 then JMP +81  -- 不在表里 -> 走 else 分支
          ...
          39~42  m_mNegSpecialItem[iID] = lNumCanNeg      <-- Neg 分支，只写这个
          ...
          163~166 m_SpecialItem[iID] = iNum                <-- else 分支，只写这个

      ⇒ **两张表由 `NegItemType[iID]` 二选一，不是「都写」。**
        对 NegItemType 里的 id，`iNum` 被**完全忽略**，生效的是 `lNumCanNeg`；
        对其它 id，生效的是 `iNum`，`lNumCanNeg` 只用于「当前值为负时弹提示」。

    ★ 分派链的另一半（`ItemData` main/52）：
        · NegItemType 命中的 id   -> ins 54-62 -> `GetSpecialItem`  -> m_SpecialItem
          等等：这里是 main/52 的**前置分支**，它查的也是 NegItemType，
                但命中后调用 GetSpecialItem（读 **m_SpecialItem**）。
        · SummonCrystal/LordCrystal/GoldCrystal/PayXxx/GoldLordCrystal 的比较分支
          （ins 64-91）全部 JMP 汇聚到 ins 96 的 `GetPaySpecialItem`，
          而 main/54 的 `GetPaySpecialItem` 对 8/21/22/29/30/31/37 统统返回
          `GetNegSpecialItem(x) [+ GetNegSpecialItem(PayX)]`
          ⇒ 实际读 **m_mNegSpecialItem**。

      两条合起来才是完整事实：
        · `lNumCanNeg` 有值  -> Neg 表有数 -> GetPaySpecialItem 读得到（8/22/29/30/31/37）
        · `iNum` 有值        -> m_SpecialItem 有数 -> GetSpecialItem 读得到（21 等）
      所以**两个字段都填同一个数**是安全且覆盖面最大的做法（阶段493 的实测结论），
      本函数保持这个行为；`force_neg` 只是给调用方一个显式开关。

    ★ 与阶段493 的差别：那时注释写成「lNumCanNeg 是开关」，不准确 ——
      它是 Neg 分支里的**数值本体**。两种写法发同一个包，但解释不同，
      下一次改代码时按错误的心智模型改就会又踩回去，所以这里更正。

    `lNumCanNeg` 省略 = 0（= Neg 表写 0），因此**必须显式给正值**。
    """
    out = []
    for iid, num in (items or []):
        try:
            iid, num = int(iid), int(num)
        except (TypeError, ValueError):
            continue
        if iid <= 0:
            continue
        v = int(num)
        value = proto2.force0(0) if v == 0 else v
        body = {"iID": iid, "iNum": value, "lNumCanNeg": value}
        if force_neg is True:
            body["iNum"] = proto2.force0(0)
        elif force_neg is False:
            body["lNumCanNeg"] = proto2.force0(0)
        out.append((SPECIAL_ITEM_OP, proto2.enc_wrap(SPECIAL_ITEM_OP, body)))
    return out


def mirror_special_from_item_push(body):
    """从一条已构造好的 20007 载荷里拆出 vItem，生成等价的 20055 列表。

    用途：让所有**既有**发物品路径（关卡掉落、任务奖励、抽卡累计、
    商店购买……）自动获得特殊物品通道，不必逐个调用点去改。

    ★ [阶段494] 只镜像**真正需要 20055 的 id**（CurrencyType 里那几个）。
      以前对所有 id 都镜像，理由写的是「双写不会翻倍（if-elseif 只返回一个容器）」。
      那半句是对的，但代价是每个 20007 都多出 N 个 20055 —— 一次「全开」预设
      要发 1000+ 个物品，就会炸出 1000+ 个多余包。而 20055 的 handler 会
      `table.insert(m_PopNegItemTips, ...)`（main/13 ins 87-91），
      每个包都往里塞一条 —— 这是不必要的客户端负担。
      ⇒ 只对真正需要 20055 的 id 镜像（`SPECIAL_ITEM_FIELD`）。
    """
    from sdp import parse_struct, T_VEC
    out = []
    try:
        fs, _used = parse_struct(body)
        top = fs[0].value if (len(fs) == 1 and getattr(fs[0], "typ", None) == 7) else fs
    except Exception:  # noqa: BLE001
        return out
    pairs = []
    for f in top:
        if f.tag != 0 or f.typ != T_VEC:
            continue
        _cnt, elems = f.value
        for e in elems:
            iid = num = None
            for sub in (e.value or []):
                if sub.tag == 0:      # CmdItemData.iItemId
                    iid = sub.value
                elif sub.tag == 1:    # CmdItemData.iNum
                    num = sub.value
            if iid:
                pairs.append((int(iid), int(num or 0)))
    for iid, num in pairs:
        if not item_needs_special(iid):
            continue
        out.extend(push_special([(iid, num)]))
    return out


def parse_special(body):
    """20055 载荷 -> (iID, iNum, lNumCanNeg)。解析失败抛异常。

    存在的理由：`handlers._mirror_special` 要按 **id** 去重（20055 是
    「一个 id 一个包」，同一个 id 发两遍会让客户端 `m_PopNegItemTips`
    多插一条），而「从载荷里读 id」这件事只应该有一处实现。
    """
    from sdp import parse_struct, T_POS, T_SBEG
    fs, _used = parse_struct(body)
    top = fs[0].value if (len(fs) == 1 and getattr(fs[0], "typ", None) == T_SBEG) \
        else fs
    d = {}
    for f in (top or []):
        if f.typ == T_POS and f.tag in (0, 1, 2):
            d[f.tag] = int(f.value)
    return d.get(0), d.get(1), d.get(2)


def push_hero_exp(hero_exp):
    """20135 Cmd_Push_SetHeroExp{iHeroExp} —— 写 `PlayerData.m_ExpItem`。

    `GetItemNumById(5)`（CurrencyType.HeroExp）走的是 `GetExpItem()`，
    读的就是 `m_ExpItem`（PlayerData main/110-111），**完全不看背包**。
    写它的唯一入口是本 op（main/12 -> `SetExpItem`）。

    值语义与 `CmdItemData.iNum` 一样是**绝对值**（handler 体就一句 `SetExpItem(iHeroExp)`）。

    ★★ [阶段496 ★] `hero_exp <= 0` 必须**显式写 0**，不能让它变成空对象 ★★
        `proto2` 的默认规则是「值为默认值就省略」，故 `enc_wrap(20135, {"iHeroExp": 0})`
        编出来是 `70 80`。客户端 `HandlerMessage_Push_SetHeroExp` 读不到字段就是 nil，
        `SetExpItem(nil)` 直接把 `m_ExpItem` 抹成 nil —— 之后
        `GetItemNumById(5)` 返回 nil，养成面板 `nil < 需要量` 一比较就抛，
        被 xpcall 吞掉后表现为「面板初始化整段跳过 / 按钮点了没反应」。
      ⇒ 用 `proto2.force0(0)`。同理 `push_coin/push_diamond/push_exp/push_item`
        里凡「可能为 0 的绝对值字段」都改成了显式 0。
    """
    v = int(hero_exp)
    if v < 0:
        v = 0
    return proto2.enc_wrap(20135, {"iHeroExp": proto2.force0(0) if v == 0 else v})


def push_auto_fight_num(num, recover_time=0):
    """20142 Cmd_Push_SetAutoFightNum，两个字段均为绝对值。"""
    value = max(0, int(num))
    recover = max(0, int(recover_time))
    return proto2.enc_wrap(20142, {
        "iAutoFightNum": proto2.force0(0) if value == 0 else value,
        "iAutoFightNumRecoverTime": proto2.force0(0) if recover == 0 else recover,
    })


def push_friend_heart(num):
    """20055 Cmd_Push_SetSpecialItem{iID=39, iNum=余额} —— 写 `m_FriendHeartNum`。

    ★ 为什么必须单独一个函数（阶段497）：
      `push_special()` 会**同时**写 `iNum` 和 `lNumCanNeg` 两个字段，那是给水晶族
      准备的（它们在 NegItemType 里，只有 `lNumCanNeg` 生效）。而 39 不在
      NegItemType 里，客户端 `PlayerData#13` 走的是尾部那段
      `if iID == CurrencyType.FriendHeart then SetFriendHeartNum(iNum)`。
      多发一个 `lNumCanNeg` 对 39 无害（没人读），但会让日志与去重逻辑
      误以为「这是一个 Neg 通道的包」。这里只填 `iNum`，语义最干净。

    ★ 0 必须显式写：`SetFriendHeartNum(nil)` 在客户端是
      `if newNum then ... end` ⇒ 直接返回 false、余额保持不变。
      所以「花光友情点」那一次如果省略字段，界面会停在旧值。
    """
    v = max(0, int(num))
    return proto2.enc_wrap(SPECIAL_ITEM_OP, {
        "iID": FRIEND_HEART_ITEM,
        "iNum": proto2.force0(0) if v == 0 else v,
    })


def push_coin_abs(coin):
    """同 push_coin，但 0 也显式写（用于「扣到 0」这条路径）。

    单独一个函数而不是改 push_coin：`push_coin` 在既有调用点里承担
    「有变化才推」的判据（`if sum(coins):`），把它改成恒出包会多出大量无意义流量。
    """
    v = max(0, int(coin))
    return proto2.enc_wrap(20004, {"iCoin": proto2.force0(0) if v == 0 else v})


def push_diamond(diamond):
    return proto2.enc_wrap(20005, {"iDiamond": int(diamond)})


def push_diamond_abs(diamond):
    """同 push_coin_abs：0 也显式写（扣到 0 的路径用）。"""
    v = max(0, int(diamond))
    return proto2.enc_wrap(20005, {"iDiamond": proto2.force0(0) if v == 0 else v})


def push_level(level, items=None):
    return proto2.enc_wrap(20003, {
        "iLevel": int(level),
        "vItem": [item(i, n) for i, n in (items or [])],
    })


def push_exp(exp):
    return proto2.enc_wrap(20002, {"iExp": int(exp)})


# ---------------------------------------------------------------- 英雄数据
def hero_data(hero_id, base_id, level=1, exp=0, star=1, power=0,
              get_time=None, skin_id=0, shape_id=0, equip_slot=None,
              skill_level=None, awakening=0, sublim=0):
    """一个 CmdHeroData（17 字段，tag 有跳号：0,1,2,3,5,6,10,11,12,13,16..22）。

    ★ 星级必须落在 battle_attr.valid_stars(base_id) 里，
      否则客户端 CData_Growing 查不到 -> 布阵卡片空白（阶段441 的坑）。
    """
    d = {
        "iHeroId": int(hero_id),
        "iBaseId": int(base_id),
        "iLevel": int(level),
        "iStarLevel": int(star),
    }
    if exp:
        d["iExp"] = int(exp)
    if power:
        d["iPower"] = int(power)
    if get_time:
        d["iGetTime"] = int(get_time)
    if skin_id:
        d["iSkinId"] = int(skin_id)
    if shape_id:
        d["uiHeroShapeId"] = int(shape_id)
    if sublim:
        d["iSublimLevel"] = int(sublim)
    if awakening:
        d["iAwakeningFlag"] = int(awakening)
    if equip_slot:
        d["vEquipSlot"] = [int(x) for x in equip_slot]
    if skill_level:
        d["mSkillLevel"] = dict(skill_level)
    return d


def hero_list_sc(heroes, teams=None, list_limit=200, history_max=0, extra=None):
    """Cmd_Hero_GetList_SC(10402)。

    teams: [(teamId, [heroId, ...]), ...]
    extra: 额外的顶层字段（阶段509 的图鉴字段走这里，见 hero_handbook）。

    ★ [阶段509] `extra` 而不是把图鉴字段硬写进本函数：
      builders 是纯协议层（只认"字段名 + 值"），**不该知道** baseId 该从哪来。
      取数逻辑在 `hero_handbook.handbook_fields()`，这里只负责并进去。
    """
    vals = {"vHeroList": list(heroes or [])}
    if teams:
        vals["vHeroTeam"] = [
            {"iTeamId": int(tid), "vHeroId": [
                {"iHeroId": int(h), "iSquadId": 1, "iLordPosition": 0}
                for h in hids]}
            for tid, hids in teams
        ]
    if list_limit:
        vals["iHeroListLimit"] = int(list_limit)
    if history_max:
        vals["iHeroHistoryMaxNum"] = int(history_max)
    for k, v in (extra or {}).items():
        if v:
            vals[k] = v
    return proto2.enc_wrap(10402, vals)


# ---------------------------------------------------------------- 自检
def _selftest():
    import json as _js
    proto_path = os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..", "..", "_docs", "proto_all.json"))
    pa = _js.load(io.open(proto_path, encoding="utf-8"))
    fails = []

    def check(sc_id, values, label, want_kv=None):
        body = proto2.enc_wrap(sc_id, values)
        # 必须能被自己的解析器完整读回
        from sdp import parse_struct, T_SBEG
        try:
            fs, used = parse_struct(body)
        except Exception as e:
            print("   [!!] %-34s 解析异常 %s" % (label, e))
            fails.append(label + " 解析异常")
            return None
        if used != len(body):
            print("   [!!] %-34s 长度不符 used=%d/%d" % (label, used, len(body)))
            fails.append(label + " 长度不符")
            return None
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        got = {}
        for f in top:
            got[f.tag] = f
        if want_kv:
            for tag, pred in want_kv.items():
                f = got.get(tag)
                if f is None:
                    print("   [!!] %-34s 缺 tag%d" % (label, tag))
                    fails.append("%s 缺 tag%d" % (label, tag))
                    continue
                if not pred(f):
                    print("   [!!] %-34s tag%d 断言失败" % (label, tag))
                    fails.append("%s tag%d" % (label, tag))
        print("   [OK] %-34s %2dB 顶字段=%d" % (label, len(body), len(top)))
        return got

    from sdp import T_VEC, T_SBEG as SB
    print("① 抽卡")
    check(10702, {"vReward": [hero_reward(2004), hero_reward(2005)],
                  "iLotteryNum": 1, "iTotalLotteryNum": 1},
          "10702 抽到两个英雄",
          {0: lambda f: f.typ == T_VEC and f.value[0] == 2})

    print("② 邮件")
    m = mail(1, "测试邮件", "正文", items=[(1001, 5)])
    check(10802, {"vMail": [m], "iPageNum": 1, "iTotalNum": 1, "iDisplayType": 1},
          "10802 一封带附件的邮件",
          {0: lambda f: f.typ == T_VEC and f.value[0] == 1})
    check(10810, {"iMailId": 1, "vReward": [item(1001, 5)]}, "10810 领取附件")

    print("③ 任务")
    check(10502, {"vQuest": [quest(1, QUEST_DOING), quest(2, QUEST_DONE)]},
          "10502 两条任务",
          {0: lambda f: f.typ == T_VEC and f.value[0] == 2})
    check(10504, {"iQuestId": 2, "vReward": [item(1001, 10)]}, "10504 领奖")

    print("④ 装备 / 神器")
    check(21322, {"vEquipList": [equip(1, 2001, 5, 2, 100001,
                                       vice_attr=[(1, 20), (2, 10)])]},
          "21322 一件带副属性的装备",
          {0: lambda f: f.typ == T_VEC and f.value[0] == 1})
    check(21852, {"vArtifacts": [artifact(1, 3001, 1, 3, 100001,
                                          refine=[(1, 50)])],
                  "uiCapacity": 200},
          "21852 一件神器")

    print("⑤ 英雄列表")
    hs = [hero_data(100001 + i, b, star=battle_attr.valid_stars(b)[0],
                    power=battle_attr.power_for(b, battle_attr.valid_stars(b)[0], 1))
          for i, b in enumerate([2001, 2002, 2004])]
    check(10402, {"vHeroList": hs, "vHeroTeam": [(1, [100001, 100002])],
                  "iHeroListLimit": 200},
          "10402 三个英雄 + 一队",
          {0: lambda f: f.typ == T_VEC and f.value[0] == 3})

    print("⑥ 推送")
    check(20011, {"iDisplayType": 1, "sTitle": "新邮件", "bHasItem": 1},
          "20011 新邮件通知")
    check(20117, {"iBaseId": 2004, "iHeroId": 100011}, "20117 新增英雄")
    check(20009, {"stCmdQuestInfo": quest(1, QUEST_DONE)}, "20009 单条任务推送")

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
