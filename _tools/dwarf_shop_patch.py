# -*- coding: utf-8 -*-
"""Optional compatibility experiment for the regular Shop product service.

BlackMarket (the Dwarven Association) has its own protocol and data model.  It
must not enable this patch by default: forcing rejected regular-shop products
visible can expose incomplete BlackMarket objects and crash its shelf renderer.
"""
import os


LUA = r'''
local out = {}
local function A(k, v) out[#out + 1] = tostring(k) .. "=" .. tostring(v) end

if _G.__WOR_DWARF_SHOP_PATCHED then
  A("already", "ok")
  return table.concat(out, ";")
end

local ok_require, P = pcall(require, 'UI/Services/Shop/Service_Shop_Product')
if not ok_require or type(P) ~= "table" then
  A("wait", "require")
  return table.concat(out, ";")
end
if type(P.IsProductShow) ~= "function" then
  A("wait", "IsProductShow")
  return table.concat(out, ";")
end

local orig = P.IsProductShow
_G.__WOR_DWARF_SHOP_ORIG = orig
P.IsProductShow = function(p, ...)
  local visible = orig(p, ...)
  if visible then return visible end

  local pt = type(p)
  if pt ~= "table" and pt ~= "userdata" then return visible end
  if p.IsOpen == false then return visible end
  if p.SoldOutStatus ~= nil and tonumber(p.SoldOutStatus) ~= 0 then
    return visible
  end

  local limitType = tonumber(p.LimitType) or 0
  local buyNum = tonumber(p.BuyNum) or 0
  local limitNum = tonumber(p.LimitNum) or 0
  if limitType ~= 0 and limitNum <= buyNum then return visible end

  local ok_level, level = pcall(function() return mtPlayerData():GetLevel() end)
  if ok_level and type(level) == "number" then
    local minLevel = tonumber(p.ShowMinLevel)
    local maxLevel = tonumber(p.ShowMaxLevel)
    if minLevel and level < minLevel then return visible end
    if maxLevel and maxLevel > 0 and level > maxLevel then return visible end
  end

  _G.__WOR_DWARF_SHOP_HITS = (_G.__WOR_DWARF_SHOP_HITS or 0) + 1
  return true
end

_G.__WOR_DWARF_SHOP_UNINSTALL = function()
  if type(_G.__WOR_DWARF_SHOP_ORIG) == "function" then
    P.IsProductShow = _G.__WOR_DWARF_SHOP_ORIG
  end
  _G.__WOR_DWARF_SHOP_PATCHED = nil
  _G.__WOR_DWARF_SHOP_ORIG = nil
  _G.__WOR_DWARF_SHOP_UNINSTALL = nil
  return "unpatched=ok"
end
_G.__WOR_DWARF_SHOP_PATCHED = true
A("patched", "ok")
return table.concat(out, ";")
'''


def enabled():
    # This targets the regular Shop service, not BlackMarket.  Keep it opt-in.
    return os.environ.get("WOR_DWARF_SHOP_PATCH", "0") != "0"


def _selftest():
    checks = {
        "module path": "Service_Shop_Product" in LUA,
        "does not fake token payment": "CanBuyWithToken" not in LUA,
        "keeps sold-out filter": "SoldOutStatus" in LUA,
        "keeps purchase-limit filter": "LimitNum" in LUA and "BuyNum" in LUA,
        "saves original function": "__WOR_DWARF_SHOP_ORIG = orig" in LUA,
        "has uninstall hook": "__WOR_DWARF_SHOP_UNINSTALL" in LUA,
        "disabled by default": not enabled(),
        "has success marker": 'A("patched", "ok")' in LUA,
    }
    failed = [name for name, ok in checks.items() if not ok]
    for name, ok in checks.items():
        print("%s %s" % ("PASS" if ok else "FAIL", name))
    if failed:
        raise SystemExit("failed: %s" % ", ".join(failed))


if __name__ == "__main__":
    _selftest()
