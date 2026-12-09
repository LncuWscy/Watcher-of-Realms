# -*- coding: utf-8 -*-
"""游戏内「作者署名」水印（右上角，常驻）—— 龙龙电玩。

【要什么】
  整个游戏画面右上角一直挂着「作者 · 龙龙电玩」，换场景、进战斗都在。

【怎么做（第一版，定稿）】
  在客户端 Lua 里建一个独立 Canvas（ScreenSpaceOverlay，sortingOrder 拉到 32000），
  上面挂一个 Text，锚点钉在右上角。Canvas 走 DontDestroyOnLoad，所以过场景不掉。

  字体走 `Font.CreateDynamicFontFromOSFont("Microsoft YaHei", N)`——这条 API 在本作
  xLua 里是导出的（`UnityEngineFontWrap._m_CreateDynamicFontFromOSFont_xlua_st_`）；
  拿不到就退到「从场上任意一个已有 Text 身上取 font」，
  两条路都断才报错（此时水印不出现，但游戏不受影响）。

【为什么不改客户端文件】
  客户端 Lua 是 5.3 字节码、还带加密包，改包要重打包签名；运行时注入一个纯 UI 对象
  不碰业务逻辑，最省事也最好撤（删掉调用点就干净了）。

【为什么不复用游戏里的 Form】
  Form 栈归 UIStack 管，塞进去会被 OpenForm/CloseForm 生命周期回收，换场景就没了。
  自建 Canvas 不归它管，才是「一直挂着」。

【幂等】
  重复注入只刷新文字与位置，不会叠出第二个。
  判据是 `GameObject.Find("WOR_AuthorMark")`。

【注意：不要克隆 TextPro】
  游戏里 128/132 个 Text 是 `TextPro`，它的 `set_text` 会做本地化
  （把文案当 LangKey 查表，并把 enabled 置 false），克隆它设完文案就读不回来了。
  本文件**不克隆任何对象**，只新建，正是为了绕开这个坑。
"""

LUA = r"""
local r = {}
local function A(k, v) r[#r + 1] = tostring(k) .. "=" .. tostring(v) end
local function P(f, d)
  local ok, v = pcall(f); if not ok then return nil end
  if v == nil then return d end
  return v
end

local AUTHOR = "作者 · 龙龙电玩"
local ROOT_NAME = "WOR_AuthorMark"
local TEXT_NAME = "AuthorText"

local ok, err = pcall(function()
  local UE = CS.UnityEngine
  local UI = CS.UnityEngine.UI

  -- ① 已经挂过就只刷新（幂等）
  local root = P(function() return UE.GameObject.Find(ROOT_NAME) end, nil)
  if root then
    local t = P(function() return root.transform:Find(TEXT_NAME) end, nil)
    if t then
      local c = P(function() return t:GetComponent(typeof(UI.Text)) end, nil)
      if c then
        c.text = AUTHOR
        c.fontSize = 26
        c.color = UE.Color(1.0, 0.86, 0.45, 1.0)
        c.enabled = true
        t.anchorMin = UE.Vector2(1, 1)
        t.anchorMax = UE.Vector2(1, 1)
        t.pivot = UE.Vector2(1, 1)
        t.anchoredPosition = UE.Vector2(-18, -12)
        t.sizeDelta = UE.Vector2(420, 40)
        c:SetAllDirty()
        A("state", "exists")
        return
      end
    end
  end

  -- ② 字体：先问系统字体，再退到场上现成的 font
  local font, fontSrc = nil, "-"
  pcall(function() font = UE.Font.CreateDynamicFontFromOSFont("Microsoft YaHei", 26) end)
  if font then fontSrc = "osfont" end
  if not font then
    pcall(function() font = UE.Font.CreateDynamicFontFromOSFont("SimHei", 26) end)
    if font then fontSrc = "osfont-simhei" end
  end
  if not font then
    local okT, arr = pcall(function() return UE.Object.FindObjectsOfType(typeof(UI.Text)) end)
    if okT and arr and arr.Length > 0 then
      for i = 0, math.min(arr.Length - 1, 60) do
        local f = nil
        pcall(function() f = arr[i].font end)
        if f then font = f; fontSrc = "stolen" break end
      end
    end
  end
  A("font", fontSrc)
  if not font then error("no font") end

  -- ③ 自建 Canvas（不归 UIStack 管，才活得久）
  if not root then
    root = UE.GameObject(ROOT_NAME)
    local canvas = root:AddComponent(typeof(UE.Canvas))
    canvas.renderMode = UE.RenderMode.ScreenSpaceOverlay
    canvas.sortingOrder = 32000
    UE.Object.DontDestroyOnLoad(root)
  end

  -- ④ 文字
  local go = UE.GameObject(TEXT_NAME)
  go.transform:SetParent(root.transform, false)
  local txt = go:AddComponent(typeof(UI.Text))
  txt.font = font
  txt.fontSize = 26
  txt.text = AUTHOR
  txt.alignment = UE.TextAnchor.UpperRight
  txt.horizontalOverflow = UE.HorizontalWrapMode.Overflow
  txt.verticalOverflow = UE.VerticalWrapMode.Overflow
  txt.raycastTarget = false          -- 别挡点击
  txt.color = UE.Color(1.0, 0.86, 0.45, 1.0)

  local rt = go.transform
  rt.anchorMin = UE.Vector2(1, 1)
  rt.anchorMax = UE.Vector2(1, 1)
  rt.pivot = UE.Vector2(1, 1)
  rt.anchoredPosition = UE.Vector2(-18, -12)
  rt.sizeDelta = UE.Vector2(420, 40)
  rt.localScale = UE.Vector3(1, 1, 1)

  _G.__WOR_AUTHOR_MARK = root
  A("state", "created")
  A("order", P(function() return canvas and canvas.sortingOrder end, 32000))
end)

if not ok then A("error", tostring(err):sub(1, 200)) end
return table.concat(r, " ; ")
"""


def build():
    return LUA
