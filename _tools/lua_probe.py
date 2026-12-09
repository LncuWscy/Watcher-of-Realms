# -*- coding: utf-8 -*-
"""在运行中的游戏里跑一段 Lua，取回返回值（用于定位文本为什么是乱码）。"""
import io, json, os, sys, time

TOOLS = os.path.dirname(os.path.abspath(__file__))

def run(lua, pid=None, timeout=30.0):
    import frida
    dev = frida.get_local_device()
    procs = [p for p in dev.enumerate_processes() if p.name.startswith('Watcher of Realms')]
    if not procs:
        return None, 'game not running'
    p = procs[0] if pid is None else [x for x in procs if x.pid == pid][0]
    session = dev.attach(p.pid)
    src = io.open(os.path.join(TOOLS, 'probe_stage312.js'), encoding='utf-8').read()
    script = session.create_script(src)
    script.load()
    script.exports_sync.attach312()
    script.exports_sync.arm312()
    script.exports_sync.set312(lua)
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(0.3)
        g = json.loads(script.exports_sync.get312())
        r = g.get('result') or {}
        if r.get('loadRc') not in (None, 0):
            return None, 'loadRc=%s %s' % (r.get('loadRc'), bytes.fromhex(r.get('errorHex') or '').decode('utf-8', 'replace'))
        if r.get('pcallRc') is not None:
            hx = r.get('hex') or ''
            out = bytes.fromhex(hx).decode('utf-8', 'replace') if hx else ''
            try:
                session.detach()
            except Exception:
                pass
            return out, None
    try:
        session.detach()
    except Exception:
        pass
    return None, 'timeout'

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local keys = {
  'Skill_mSkillName_243901_1', 'Skill_mSkillName_236901_1',
  'Unit_mName_2439', 'Unit_mName_2369',
  'Awakening_mAwakeningDesc_2439_1', 'Awakening_mAwakeningDesc_2369_1',
}
for _, k in ipairs(keys) do
  local ok, v = pcall(function() return CS.LanguageMgr.GetLanguageValue(0, k) end)
  p(k .. ' => ' .. (ok and tostring(v) or ('ERR '..tostring(v))))
end
local function show(tag, r)
  if r == nil then p(tag..' => nil'); return end
  if r.GetError and r:GetError() then p(tag..' => MISSING'); return end
  p(tag..' => name='..tostring(r.m_mSkillName)..' | desc='..tostring(r.m_mSkillDesc))
end
local ok1, r1 = pcall(function() return CData_Skill:GetValue_ByIDAndSkillLevel(243901, 1) end)
show('Skill243901.1', ok1 and r1 or nil)
local ok2, r2 = pcall(function() return CData_Skill:GetValue_ByIDAndSkillLevel(236901, 1) end)
show('Skill236901.1', ok2 and r2 or nil)
local ok3, a1 = pcall(function() return CData_Awakening:GetValue_ByHeroIDAndAwakeningID(2439, 1) end)
if ok3 and a1 and a1.GetError and not a1:GetError() then
  p('Awak2439.1 => '..tostring(a1.m_mAwakeningDesc))
else p('Awak2439.1 => MISSING') end
local ok4, u1 = pcall(function() return CData_Unit:GetValue_ByID(2439) end)
if ok4 and u1 and u1.GetError and not u1:GetError() then
  p('Unit2439 => '..tostring(u1.m_mName)..' / '..tostring(u1.m_mHeroDesignation))
else p('Unit2439 => MISSING') end
return table.concat(out, '\n')
"""

if __name__ == '__main__':
    out, err = run(LUA)
    print('ERR:', err) if err else print(out)
