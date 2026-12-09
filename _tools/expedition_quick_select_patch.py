# -*- coding: utf-8 -*-
"""Include destroyable molten-rock slabs in the expedition quick selector."""
import os

ENV = "WOR_EXPEDITION_QUICK_SELECT_PATCH"

LUA = r"""
local result = {}
local function report(k, v)
  result[#result + 1] = tostring(k) .. "=" .. tostring(v)
end
if _G.__WOR_EXPEDITION_QUICK_SELECT_PATCHED then
  report("state", "already")
  return table.concat(result, " ; ")
end

local ok, err = pcall(function()
  local class = CData_KeyLevelBase
  if type(class) ~= "table" then
    local mt = getmetatable(class)
    class = mt and mt.__index
  end
  if type(class) ~= "table" then
    report("state", "class-unavailable")
    return
  end
  if type(class.GetAll) ~= "function" then
    report("state", "GetAll-missing")
    return
  end
  local original = class.GetAll
  class.GetAll = function(self, ...)
    local all = original(self, ...)
    local rock = all and all[2]
    local changed = 0
    if rock then
      for _, row in pairs(rock) do
        if row and tonumber(row.m_CanDestroy) == 1
            and tonumber(row.m_CanQuickSelect) ~= 1 then
          row.m_CanQuickSelect = 1
          changed = changed + 1
        end
      end
    end
    return all
  end
  _G.__WOR_EXPEDITION_QUICK_SELECT_PATCHED = true
  report("patched", "kind2-destroyable-levels")
end)

if not ok then report("error", tostring(err):sub(1, 180)) end
return table.concat(result, " ; ")
"""


def enabled():
    value = os.environ.get(ENV, "1")
    return str(value).strip().lower() not in ("0", "off", "false", "no", "")
