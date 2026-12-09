# -*- coding: utf-8 -*-
"""Move the beginner summon pool into the client's fixed tutorial tab.

The summon UI ignores server activity-vector order.  It sorts the converted
pool objects by descending ``m_Order``, copied from CData_Lottery's display
weight. Keep every native pool object and put the beginner pool in slot two.
"""

import os
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(os.path.dirname(TOOLS), "WOR_Offline", "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

BEGINNER_POOL_ID = 29135

LUA_TEMPLATE = r'''
local BEGINNER_ID = 29135
local ROTATION_ID = __ROTATION_ID__
local STATE_KEY = "__WOR_BEGINNER_POOL_ORDER_PATCH_V1"

local function find_pool(pools, pool_id)
  if type(pools) ~= "table" then return nil end
  local direct = pools[pool_id] or pools[tostring(pool_id)]
  if type(direct) == "table" then return direct end
  for _, pool in pairs(pools) do
    if type(pool) == "table" and
       tonumber(pool.m_PoolId or pool.PoolId or pool.iPoolId or pool.ID) == pool_id then
      return pool
    end
  end
  return nil
end

local function cfg_weight(pool)
  if type(pool) ~= "table" then return nil end
  local cfg = pool.m_cfg
  return tonumber(type(cfg) == "table" and cfg.m_DisplayWeight) or tonumber(pool.m_Order)
end

local activity = mtActivityData and mtActivityData() or nil
if type(activity) ~= "table" then
  return "state=wait;reason=no-activity"
end

local state = rawget(_G, STATE_KEY)
if type(state) ~= "table" then
  local owner = activity.class
  if type(owner) ~= "table" or type(owner.GetAllLotteryPool) ~= "function" then
    return "state=wait;reason=no-class-method"
  end

  state = {
    original = owner.GetAllLotteryPool,
    rotation_id = ROTATION_ID,
    last_rotation_id = nil,
  }

  state.patch = function(pools)
    local beginner = find_pool(pools, BEGINNER_ID)
    local ordered, seen = {}, {}
    for _, pool in pairs(pools or {}) do
      if type(pool) == "table" and not seen[pool] then
        seen[pool] = true
        local weight = cfg_weight(pool)
        if not weight then return false, "weight-missing" end
        pool.m_Order = weight
        if pool ~= beginner then ordered[#ordered + 1] = pool end
      end
    end
    if type(beginner) ~= "table" then return false, "pool-missing" end
    table.sort(ordered, function(a, b)
      if a.m_Order ~= b.m_Order then return a.m_Order > b.m_Order end
      return tonumber(a.m_PoolId or a.PoolId or a.iPoolId or a.ID) <
             tonumber(b.m_PoolId or b.PoolId or b.iPoolId or b.ID)
    end)
    table.insert(ordered, math.min(2, #ordered + 1), beginner)
    -- Unique integer ranks make the tutorial slot independent of event ties.
    for index, pool in ipairs(ordered) do pool.m_Order = #ordered - index + 1 end
    return true, string.format("beginner=%d;slot=%d", beginner.m_Order,
      math.min(2, #ordered))
  end

  owner.GetAllLotteryPool = function(self, ...)
    local pools = state.original(self, ...)
    state.patch(pools)
    return pools
  end
  rawset(_G, STATE_KEY, state)
else
  state.rotation_id = ROTATION_ID
end

local ok, pools = pcall(activity.GetAllLotteryPool, activity)
if not ok then
  return "state=wait;reason=get-all-failed;error=" .. tostring(pools)
end
local changed, detail = state.patch(pools)
if not changed then
  return "state=wait;reason=" .. tostring(detail)
end

local beginner = find_pool(pools, BEGINNER_ID)
local rotation = find_pool(pools, ROTATION_ID)
return string.format("state=patched;beginner_id=%d;beginner_order=%s;rotation_id=%d;rotation_order=%s",
  BEGINNER_ID, tostring(beginner and beginner.m_Order), ROTATION_ID,
  tostring(rotation and rotation.m_Order))
'''


def active_blue_pool_id():
    import gacha

    for pool_id, spec in gacha.active_rotation_pool_specs().items():
        if str((spec or {}).get("rotation_group") or "") == "blue":
            return int(pool_id)
    return 0


def build():
    pool_id = active_blue_pool_id()
    return LUA_TEMPLATE.replace("__ROTATION_ID__", str(pool_id))


if __name__ == "__main__":
    print("active_blue_pool_id=%d" % active_blue_pool_id())
    print(build())
