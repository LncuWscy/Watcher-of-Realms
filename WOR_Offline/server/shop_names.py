# -*- coding: utf-8 -*-
"""货架 / 商店类型的**显示名**（阶段485d）。

【为什么单独一张表，不读配置】
  muf 导出的 `Shelf.bytes` 里 `m_mShelfName`（本地化列）**整列不落盘**，
  读出来全是 None；`AllLanguageTemplete.bytes` 导出后也是 0 行。
  所以服务端拿不到真名 —— 但**客户端内存里有**。

【这份数据怎么来的（可复现）】
  游戏跑起来后 attach，跑 `_tools/lua_dumpshelfnames.lua`，
  读 `CData_Shelf:GetAll()` 的 `m_mShelfName` 与
  `CData_ShopType:GetAll()` 的 `m_mShopTypeName`，原样贴到这里。
  数据源是客户端自己的表，不是我编的。

【为什么必须填真名】
  `UI/Component/LeftTab/Compatible/LeftTab_CommonMainItem:SetName`（#main/10）
  是 `Text('c_SelectText').text = name` —— **原样显示**，不做任何查表。
  所以服务端发「货架3008」，tab 上就真的是「货架3008」；
  发「活动副本商店」，才是玩家该看到的那个名字。
  `ActivityData_Shop.__ParseSelfData` 里还有一层：
      if m_ActData44.MultiLanguage[sShelfName] then shelf.Name = 那个文案 end
  但实测这台客户端的 `MultiLanguage` 是空表（ML_n=0），
  所以「直接发中文文案」是唯一有效路径。

【维护】
  客户端更新后名字可能变。重跑 lua_dumpshelfnames.lua 覆盖即可。
  `SHELF_NAME` 缺项时回落到「商店类型名 + 序号」，**绝不回落「货架<id>」**
  （那正是这次 bug 的可见症状之一）。
"""

# shelfId -> 显示名（来自客户端 CData_Shelf.m_mShelfName）
SHELF_NAME = {
    1901: "觉醒商店",
    2001: "竞技场商店",
    2101: "公会商店",
    2201: "巅峰霸主商店",
    2301: "超哥商店",
    2701: "魔兵商店",
    3001: "活动副本商店",
    3002: "活动副本商店",
    3004: "活动副本商店",
    3005: "活动副本商店",
    3006: "活动副本商店",
    3007: "活动副本商店",
    3008: "活动副本商店",
    3009: "一周年商店",
    3010: "武士商店",
    3011: "大圣商店",
    3012: "吕布貂蝉商店",
    3013: "2周年商店",
    3014: "文旅活动",
    3015: "公版IP",
    3016: "守护泰亚普通商店",
    3017: "守护泰亚特殊商店",
    3018: "G",
    3019: "复活节",
    3020: "A联动",
    3021: "修仙",
    3022: "三周年",
}

# shopTypeId -> 显示名（来自客户端 CData_ShopType.m_mShopTypeName）
SHOP_TYPE_NAME = {
    190: "觉醒商店",
    200: "竞技场商店",
    210: "公会商店",
    220: "巅峰霸主商店",
    230: "超哥商店",
    270: "魔兵商店",
    300: "活动副本",
    400: "首领商店",
    40: "商店",     # Common：客户端 CData_ShopType 没有 40（那是我们自己归并的）
}


def shelf_name(shelf_id, shop_type_id=None, index=0):
    """货架显示名。有真名用真名；没有就用类型名（不造「货架<id>」）。"""
    sid = int(shelf_id or 0)
    if sid in SHELF_NAME:
        return SHELF_NAME[sid]
    tid = int(shop_type_id or 0)
    base = SHOP_TYPE_NAME.get(tid)
    if base:
        return base if not index else "%s%d" % (base, int(index))
    return "商店"


def type_name(shop_type_id):
    """商店类型显示名（左栏主 tab 上那行字）。"""
    return SHOP_TYPE_NAME.get(int(shop_type_id or 0), "商店")
