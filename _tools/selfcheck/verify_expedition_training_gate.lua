local source = {
  [120] = {m_ChapterTypeId=120, m_OpenPara=1008004, GetError=function() return false end},
  [10] = {m_ChapterTypeId=10, m_OpenPara=1001001, GetError=function() return false end},
}
CData_ChapterType = {
  GetValue_ByChapterTypeId=function(_, id) return source[id] end,
}
dofile('_tools/expedition_training_gate_patch.lua')
local gate = assert(_G.__WOR_EXPEDITION_TRAINING_GATE)
assert(gate.installed, gate.error)
assert(CData_ChapterType:GetValue_ByChapterTypeId(120).m_OpenPara == 1007009)
assert(CData_ChapterType:GetValue_ByChapterTypeId(10).m_OpenPara == 1001001)
assert(gate.applied)
print('PASS: ChapterType 120 training gate changed to campaign N7-9 only')
