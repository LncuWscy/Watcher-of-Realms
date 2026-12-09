# -*- coding: utf-8 -*-
"""阶段506：关闭装备边框的**粒子特效**（保留品质颜色与品级名）。

=================================================================
【为什么动客户端，而不是服务端】
=================================================================
用户报「角色养成里切装备会卡，切一件卡一会儿」（换到衣服卡一下、换到鞋子再卡一下）。

排查过程（每一步都是实测，不是推测）：

| 环节 | 实测值 | 结论 |
|---|---|---|
| 服务端 609 件全量属性计算 | 1.7 ms | 不是瓶颈 |
| 客户端 `IsRecommendEquip` × 609 | 0.4 ms | 不是瓶颈 |
| 资源依赖检查 `DownloadFileOnDependWithProgress` × 10 | **0.12 ms** | 不是瓶颈 |
| 服务端 `21321` 全量列表 | 52 ms | 只在开面板时跑一次 |
| 客户端单件 `GetEquipAttrDetail` × 20 | 0.3 ms | 不是瓶颈 |

计算、网络、下载三条路都排除了。**唯一在这轮发生变化的是渲染层**：

```
                  带粒子特效的装备数     用到的框图数
迁移前（全 1★）        0 / 609              1 张（1101 白框）
迁移后（六档）       244 / 609              6 张（1103..1108）
```

`fx_ui_farme_y` / `fx_ui_farme_r` 每个都是 **5×ParticleSystem + 5×Material +
8×CanvasRenderer**（UnityPy 解包 `StreamingAssets/Art/fx_ui_farme_*.unity3d` 实测）。
切装备时卡片重建 → `_TryRecycleEquipFrameEffect` 先 Destroy 旧特效、再实例化新的，
244 件里任何一件被翻到就付一次这个代价 —— 与「切一下卡一下」的时间形状完全吻合。

=================================================================
【落点：为什么改 SetEquipFrameEffect 而不是删 m_QualityEffect】
=================================================================
`UI/Common/EquipUIHelper` proto#4 `SetEquipFrameEffect(comp, quality)` 的判定序：

```
0018  if string.IsNullOrEmpty(row.m_QualityEffect) → 直接收工（不建任何特效）
0039  local eff = row.m_QualityEffect
0044  if eff == 'fx_ui_farme_y' → 'ItemQualityEffect/yellow'
0054  if eff == 'fx_ui_farme_r' → 'ItemQualityEffect/red'
0069  local node = 'c_EquipBgEffect_' .. eff   → 实例化粒子
```

**边框颜色不在这里**。颜色走的是另一条链：
`EquipUIHelper` proto#1 `SetEquipInfo` pc114-115 的
`c_Frame` = `"common_Image_Depot_110" .. ItemQuality`（图集 sprite）。
所以让 `SetEquipFrameEffect` 提前 return，**只掉粒子、不掉颜色**，
六档品级（蓝/紫/金/红/橙）与品级名完全保留。

== 为什么不建议的替代方案 ==
· 改 `ItemQuality.m_QualityEffect` 为空：那是 muf 配置表，改它等于伪造配置，
  而且服务端没有任何通道能改客户端的 muf。
· 降星到 6★：会真的改变品级分布（用户明确要求保留颜色）。

=================================================================
【注入形态】
=================================================================
`UI/Common/EquipUIHelper` 的主块尾部是 `RETURN A=0 B=2`（返回 1 个值 = 类表本身），
**没有 metatable**（与 `free_entry_patch.py` 注释里那条机制性结论一致：
Data 类是 setmetatable(inst,{__index=cls})，UI Form/Helper 是直接返回表）。
所以这里对 `require('UI/Common/EquipUIHelper')` 的返回表直接换方法。

开关：`WOR_EQUIP_FX=0` 可关掉本补丁（回退到原生粒子特效）。

自检：python equip_fx_patch.py
"""
import os

ENV = "WOR_EQUIP_FX"

LUA = r"""
local r = {}
local function A(k, v) r[#r + 1] = tostring(k) .. "=" .. tostring(v) end
local function P(f, d)
  local ok, v = pcall(f)
  if not ok then return d end
  if v == nil then return d end
  return v
end

-- 幂等：重复注入只回报状态（重复包装会让每次调用都进一层新闭包）
if _G.__WOR_EQUIP_FX_OFF then
  A("state", "already")
  return table.concat(r, " ; ")
end

local okAll, errAll = pcall(function()
  -- ① 取模块返回表（UI Helper 是 RETURN 类表，没有 metatable）
  local M = P(function() return require("UI/Common/EquipUIHelper") end, nil)
  if type(M) ~= "table" then
    A("helper", "nil")
    return
  end
  A("helper", "ok")

  -- ② 先确认落点存在（不存在就别假装成功）
  local orig = M.SetEquipFrameEffect
  if type(orig) ~= "function" then
    A("SetEquipFrameEffect", "missing")
    return
  end
  A("orig", "found")

  -- ③ 还要把它内部会用到的「回收旧特效」保留下来 ——
  --    如果我们只是不建新特效，但旧特效对象还挂在 card 上，切装备时仍会残留。
  --    所以包装体里**主动回收一次**，再直接返回。
  local recycle = M._TryRecycleEquipFrameEffect
  A("recycle", type(recycle))

  local calls = 0
  M.SetEquipFrameEffect = function(self, quality)
    calls = calls + 1
    -- 回收上一次留下的粒子（若存在），然后**不建新的**。
    -- 这样卡片上永远没有粒子对象，切装备就没有 Destroy/Instantiate 的代价。
    if type(recycle) == "function" then
      pcall(function() recycle(self) end)
    end
    return nil
  end
  _G.__WOR_EQUIP_FX_OFF = true
  A("patched", "SetEquipFrameEffect -> no-op(+recycle)")
end)

if not okAll then
  A("err", tostring(errAll):sub(1, 160))
end
return table.concat(r, " ; ")
"""


def enabled():
    v = os.environ.get(ENV, "0")
    return str(v).strip().lower() not in ("0", "off", "false", "no", "")


def _selftest():
    """`python equip_fx_patch.py` —— 静态检查补丁体（不连游戏）。"""
    fails = []

    def ck(cond, msg, detail=None):
        if not cond:
            fails.append(msg)
            print("   FAIL %s%s" % (msg, "" if detail is None else "  %r" % (detail,)))
        else:
            print("   ok  %s" % msg)

    print("① 补丁体关键要素")
    ck('require("UI/Common/EquipUIHelper")' in LUA, "取 EquipUIHelper 模块表")
    ck("M.SetEquipFrameEffect" in LUA, "改的是 SetEquipFrameEffect")
    ck("_TryRecycleEquipFrameEffect" in LUA, "先回收旧粒子（避免残留）")
    ck("__WOR_EQUIP_FX_OFF" in LUA, "幂等标记")
    # 关键：不能碰边框颜色那条链
    ck("common_Image_Depot" not in LUA, "不碰边框图集（颜色保留）")
    ck("c_Frame" not in LUA, "不碰 c_Frame（颜色保留）")
    ck("SetEquipInfo" not in LUA, "不碰 SetEquipInfo（图标/等级/属性都不动）")

    print("② 开关")
    old = os.environ.get(ENV)
    try:
        os.environ[ENV] = "0"
        ck(enabled() is False, "WOR_EQUIP_FX=0 关闭")
        os.environ[ENV] = "1"
        ck(enabled() is True, "WOR_EQUIP_FX=1 开启")
        os.environ.pop(ENV, None)
        ck(enabled() is False, "缺省关闭")
    finally:
        if old is None:
            os.environ.pop(ENV, None)
        else:
            os.environ[ENV] = old

    print("③ Lua 语法（用真编译器校验，避免少个 end 静默不生效）")
    exe = None
    _here = os.path.dirname(os.path.abspath(__file__))   # 自测用，不写死作者机器路径
    for cand in (os.path.join(_here, "lua.exe"), "lua", "lua54", "lua53"):
        try:
            import subprocess
            p = subprocess.run([cand, "-v"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            if p.returncode == 0 or "Lua" in (p.stdout or "") + (p.stderr or ""):
                exe = cand
                break
        except Exception:                               # noqa: BLE001
            continue
    if exe:
        import subprocess
        import tempfile
        fd, path = tempfile.mkstemp(suffix=".lua")
        os.close(fd)
        try:
            import io
            io.open(path, "w", encoding="utf-8").write(LUA)
            # ⚠️ 路径要转成 Lua 里的正斜杠：`lua -e "...loadfile('C:\U...')"` 里的
            #   `\U` 会被当成非法转义序列（实测报 invalid escape sequence near ''C:\\U'）。
            lua_path = path.replace("\\", "/")
            p = subprocess.run([exe, "-e", "assert(loadfile('%s'))" % lua_path],
                               capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            ck(p.returncode == 0, "Lua 编译通过", (p.stderr or "")[:200])
        finally:
            try:
                os.remove(path)
            except Exception:                           # noqa: BLE001
                pass
    else:
        print("   skip  本机没有 lua.exe，跳过语法编译（运行时 loadRc 会暴露）")

    print()
    if fails:
        print("FAILED %d 项" % len(fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
