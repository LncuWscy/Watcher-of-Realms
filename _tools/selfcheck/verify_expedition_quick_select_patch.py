"""Run the native selector initializer against the quick-select hotfix."""
from pathlib import Path
import re
import sys
import os

ROOT = Path(__file__).resolve().parents[2]
lua_test_deps = os.environ.get('WOR_LUA_TEST_DEPS')
if lua_test_deps:
    sys.path.insert(0, lua_test_deps)
sys.path.insert(0, str(ROOT / '_tools'))
sys.path.insert(0, str(ROOT / '_tools' / 'selfcheck'))
from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import standard_chunk
import expedition_quick_select_patch


def module_chunk(wanted):
    raw = (ROOT / 'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
    raw = raw.translate(bytes(i ^ 42 for i in range(256)))
    starts = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
    for start, end in zip(starts, starts[1:]):
        name = re.search(rb'/([^/]+\.lua)', raw[start + 30:start + 500])
        if name and name[1] == wanted:
            return standard_chunk(raw[start:end])
    raise AssertionError('native module not found: %r' % wanted)


lua = LuaRuntime(encoding=None)
lua.execute(b'''
function noop() end
function class(name, super)
  local t={super=super}; t.__index=t
  t.new=function() return setmetatable({},t) end
  return t
end
function require() return {} end
RawInterface=noop; RegisterLuaUI=noop
GetCommonText=function(value) return value end
DocDefines=setmetatable({}, {__index=function(_,key) return key end})
''')
form_class = lua.eval(b'load')(module_chunk(b'Form_ExpeditionBatchPopUp.lua'))()
lua.globals().FormClass = form_class
lua.execute(b'''
all={}
CData_KeyLevelBase={}
for _,kind in ipairs({1,2,4}) do
  all[kind]={}
  local low,high=1,5
  if kind==4 then low=3 end
  for level=low,high do
    all[kind][level]={m_Kind=kind,m_Level=level,
      m_CanDestroy=1,m_CanQuickSelect=(kind==2 and 0 or 1)}
  end
end
all[2][6]={m_Kind=2,m_Level=6,m_CanDestroy=0,m_CanQuickSelect=0}
function CData_KeyLevelBase:GetAll() return all end
''')

result = lua.execute(expedition_quick_select_patch.LUA.encode('utf-8'))
assert result == b'patched=kind2-destroyable-levels', result
lua.execute(b'''
local instance=FormClass.new()
instance.m_PageDic={}
instance:_InitKindConfigCache()
assert(instance.m_KindDic[2] ~= nil)
assert(#instance.m_KindDic[2] == 5)
assert(all[2][6].m_CanQuickSelect==0)
for level=1,5 do
  assert(instance.m_KindDic[2][level].m_Level==level)
  assert(instance.m_KindDic[2][level].m_CanQuickSelect==1)
end
assert(instance.m_KindDic[1] and #instance.m_KindDic[1]==5)
assert(instance.m_KindDic[4] and #instance.m_KindDic[4]==3)
''')
print('PASS native quick selector includes destroyable molten-rock levels 1-5')
