# -*- coding: utf-8 -*-
"""Keep the gem entry consistent with native quality and unlock restrictions."""
import os

ENV = "WOR_EQUIP_GEM_PATCH"

LUA = r"""
local r = {}
local function A(k, v) r[#r + 1] = tostring(k) .. "=" .. tostring(v) end
local function P(f, d)
  local ok, v = pcall(f)
  if not ok or v == nil then return d end
  return v
end

if _G.__WOR_EQUIP_GEM_PATCHED then
  A("state", "already")
  return table.concat(r, " ; ")
end

local okAll, errAll = pcall(function()
  local inst = P(function() return mtEquipData() end, nil)
  if inst == nil then A("equip", "no-instance"); return end
  local cls = P(function() return getmetatable(inst).__index end, nil)
  if type(cls) ~= "table" then A("equip", "no-class"); return end
  if type(cls.IsEquipCanUseGem) ~= "function" then
    A("IsEquipCanUseGem", "missing")
    return
  end
  cls.IsEquipCanUseGem = function(self, equipData)
    if equipData == nil then return false end
    local unlocked = P(function()
      local functions = mtFunctionData()
      return functions:IsUnlock(MTTD.Function_EquipGem, functions.FunctionType.Base)
    end, false)
    if not unlocked then return false end
    local qualities = {[6]=true, [8]=true, [10]=true, [11]=true, [12]=true, [13]=true}
    return qualities[equipData.iQuality] == true
  end
  P(function() inst:ClearEquipGemConfigs() end, nil)
  _G.__WOR_EQUIP_GEM_PATCHED = true
  A("patched", "IsEquipCanUseGem")
end)

if not okAll then A("err", tostring(errAll):sub(1, 160)) end
return table.concat(r, " ; ")
"""


def enabled():
    value = os.environ.get(ENV, "1")
    return str(value).strip().lower() not in ("0", "off", "false", "no", "")


def _selftest():
    import io
    import subprocess
    import tempfile

    fails = []

    def check(condition, message):
        print("   %s %s" % ("ok  " if condition else "FAIL", message))
        if not condition:
            fails.append(message)

    check("mtEquipData()" in LUA, "uses the EquipData instance")
    check("getmetatable(inst).__index" in LUA, "patches the Data class table")
    check("cls.IsEquipCanUseGem" in LUA, "patches only gem eligibility")
    check("__WOR_EQUIP_GEM_PATCHED" in LUA, "is idempotent")

    here = os.path.dirname(os.path.abspath(__file__))
    exe = None
    for candidate in (os.path.join(here, "lua.exe"), "lua", "lua53", "lua54"):
        try:
            probe = subprocess.run([candidate, "-v"], capture_output=True)
            if probe.returncode == 0:
                exe = candidate
                break
        except OSError:
            pass
    if exe:
        fd, path = tempfile.mkstemp(suffix=".lua")
        os.close(fd)
        try:
            io.open(path, "w", encoding="utf-8").write(
                "local function patch()\n" + LUA + "\nend\nreturn patch\n")
            result = subprocess.run(
                [exe, "-e", "assert(loadfile('%s'))" % path.replace("\\", "/")],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            check(result.returncode == 0, "Lua compiles")
        finally:
            os.remove(path)
    else:
        print("   skip Lua compiler unavailable")

    print("ALL PASS" if not fails else "FAILED %d" % len(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(_selftest())
