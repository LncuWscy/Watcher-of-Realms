# -*- coding: utf-8 -*-
"""Fix the overlapping two-line title in the official first-stage intro."""

LUA = r"""
local out = {}
local function A(k, v) out[#out + 1] = tostring(k) .. "=" .. tostring(v) end
local function P(f, d)
  local ok, v = pcall(f)
  if not ok or v == nil then return d end
  return v
end

local ok, err = pcall(function()
  local UE = CS.UnityEngine
  local UI = CS.UnityEngine.UI
  local texts = UE.Object.FindObjectsOfType(typeof(UI.Text))
  local title, subtitle = nil, nil
  for i = 0, texts.Length - 1 do
    local t = texts[i]
    local value = P(function() return t.text end, "")
    if value == "荒芜之地" then title = t end
    if value == "指挥官归来" then subtitle = t end
  end
  A("title", title and "found" or "missing")
  A("subtitle", subtitle and "found" or "missing")
  if not title or not subtitle then return end

  local id = P(function() return subtitle.gameObject:GetInstanceID() end, 0)
  _G.__WOR_TITLE_LAYOUT_FIXED = _G.__WOR_TITLE_LAYOUT_FIXED or {}
  if _G.__WOR_TITLE_LAYOUT_FIXED[id] then
    A("state", "already")
    return
  end

  local function corners(rt)
    local arr = CS.System.Array.CreateInstance(typeof(UE.Vector3), 4)
    rt:GetWorldCorners(arr)
    local lo, hi = arr[0].y, arr[0].y
    for j = 1, 3 do
      lo = math.min(lo, arr[j].y)
      hi = math.max(hi, arr[j].y)
    end
    return lo, hi
  end

  local tr = title.rectTransform
  local sr = subtitle.rectTransform
  local titleBottom = corners(tr)
  local _, subtitleTop = corners(sr)
  local canvas = P(function() return subtitle.canvas end, nil)
  local scale = P(function() return canvas.scaleFactor end, 1)
  if not scale or scale <= 0 then scale = 1 end
  local gap = 12 * scale
  local shiftWorld = subtitleTop - (titleBottom - gap)
  A("titleBottom", string.format("%.2f", titleBottom))
  A("subtitleTop", string.format("%.2f", subtitleTop))
  if shiftWorld > 0 then
    local p = sr.anchoredPosition
    sr.anchoredPosition = UE.Vector2(p.x, p.y - shiftWorld / scale)
    subtitle:SetAllDirty()
    A("shift", string.format("%.2f", shiftWorld / scale))
    A("state", "fixed")
  else
    A("shift", "0")
    A("state", "clean")
  end
  _G.__WOR_TITLE_LAYOUT_FIXED[id] = true
end)

if not ok then A("error", tostring(err):sub(1, 240)) end
return table.concat(out, " ; ")
"""


def build():
    return LUA
