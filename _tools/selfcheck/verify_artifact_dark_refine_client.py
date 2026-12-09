"""Execute native result forms and artifact update handlers with real server wire data."""
import re
import unittest

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import ROOT, standard_chunk
import artifact_handlers as H
import artifact_proto as P
import test_artifact_dark_refine as server_tests


class ArtifactDarkRefineClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (ROOT / 'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
        raw = raw.translate(bytes(i ^ 42 for i in range(256)))
        offsets = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
        cls.chunks = {}
        for start, end in zip(offsets, offsets[1:]):
            name = re.search(rb'/([a-zA-Z0-9_]+)\.lua', raw[start+30:start+400])
            if name and name[1] in (b'Form_ArtifactRefineSuccess', b'Form_ArtifactRefineSuccess2', b'ArtifactData'):
                cls.chunks[name[1].decode()] = standard_chunk(raw[start:end])

    def setUp(self):
        self.server = server_tests.ArtifactDarkRefineTests()
        self.server.setUp()
        self.addCleanup(self.server.doCleanups)
        self.lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop() end
          function class(name,base)
            local c={super=base}; c.__index=c; c.new=function() return c end;return c
          end
          function require(name) return {OnActive=noop,RefreshItem=noop} end
          RawInterface=noop;RegisterLuaUI=noop
          DocDefines=setmetatable({},{__index=function(_,k) return k end})
          GetCommonText=function(k) return k end
          AutoPlayAudio=noop;MTTDProto={AritfactRefineType_Dark=3}
          function string.replace(s,a,b) return string.gsub(s,a,b) end
          function string.splitToNumber(s,sep)
            local t={};for n in string.gmatch(s,'[^'..sep..']+') do t[#t+1]=tonumber(n) end;return t
          end
          local cfg={GetError=function() return false end,m_NumRange='300,1500',
            m_mDesc='attribute',m_AttrIcon='icon'}
          CData_ArtifactDarkRefine={GetValue_ByType=function()
            return {{m_AttrId='13'},{m_AttrId='24'}} end,
            GetValue_ByTypeAndAttrId=function() return cfg end}
          CData_Attribute={GetValue_ByID=function() return cfg end}
          mtHeroData=function() return {GetHeroAttrStr=function(_,id,val) return tostring(val) end} end
          function widget()
            local w={SetActive=noop,SetAtlasSprite=noop,texts={}}
            w.Text=function(self,name)
              if not self.texts[name] then self.texts[name]={} end;return self.texts[name] end
            w.Image=function() return w end;return w
          end
          UIHelper={GetTemplateCache=function(w) return w end}
          EventCenter={Broadcast=noop};EventDefine={Equip_Af_Data_Changed=1}
          function makePanel(cls,row,first,skip)
            current=row
            mtArtifactData=function() return {GetAfDataById=function() return current end,
              GetArtifactRefineSkipAnim=function() return skip end} end
            local p={m_CurrentArtifactData={data={iItemUid=row.iItemUid}},
              m_Msg1=false,m_Msg2={},m_IsFirst=first,m_IsSkipAnim=skip,
              m_MainFrame_Animations={},_SetAnimationsEnabled=noop,KillTimer=noop,
              SetTimer=function(self,id,t,cb) self.timer=cb end,Hide=function(self) self.hidden=true end}
            setmetatable(p,{__index=function(self,k)
              if cls[k] then return cls[k] end
              if k=='m_PlayAnimation' then return nil end
              if k:match('^m_') then local w=widget();rawset(self,k,w);return w end
            end})
            return p
          end
        ''')
        self.form = self.lua.eval(b'load')(self.chunks['Form_ArtifactRefineSuccess'])()
        self.data = self.lua.eval(b'load')(self.chunks['ArtifactData'])()

    def table(self, obj):
        if isinstance(obj, dict):
            return self.lua.table_from({k.encode(): self.table(v) for k, v in obj.items()})
        if isinstance(obj, list):
            return self.lua.table_from([self.table(v) for v in obj])
        return obj.encode() if isinstance(obj, str) else obj

    def wire(self):
        return self.table(server_tests.decode_update_artifact(P.push_update([self.server.artifact])))

    def test_unfixed_first_pending_reproduces_the_reported_native_exception(self):
        row = self.table({'iItemUid': 1, 'vTmpDarkAttrs': [{'uiAttrId': 24, 'uiValue': 951}]})
        panel = self.lua.globals().makePanel(self.form, row, True, True)
        with self.assertRaisesRegex(Exception, 'vDarkAttrs'):
            self.form[b'OnActive'](panel)

    def test_first_result_renders_and_closes_in_both_native_animation_modes(self):
        self.server.roll()
        for skip in (True, False):
            with self.subTest(skip=skip):
                panel = self.lua.globals().makePanel(self.form, self.wire(), True, skip)
                self.form[b'OnActive'](panel)
                if panel[b'timer'] is not None:
                    panel[b'timer']()
                self.form[b'OnBtnCloseClicked'](panel)
                self.assertTrue(panel[b'hidden'])
                cache = panel[b'm_DarkAttrItem2_10']
                self.assertEqual(cache[b'texts'][b'c_DarkAttriTxt'][b'text'], b'attribute')
                self.assertEqual(cache[b'texts'][b'c_DarkAttriNum'][b'text'], b'951')

    def test_native_artifact_update_clears_pending_after_accept_or_reject(self):
        for take in (True, False):
            with self.subTest(accept=take):
                self.server.artifact.pop('vTmpDarkAttrs', None)
                self.server.artifact['vDarkAttrs'] = [{'uiAttrId': 24, 'uiValue': 951}]
                self.server.roll([(13, 595)])
                old = self.wire()
                self.data[b'm_vArtifacts'] = self.lua.table_from([old])
                self.server.choose(take)
                msg = self.lua.table_from({b'vArtifacts': self.lua.table_from([self.wire()])})
                self.data[b'Push_UpdateArtifactData'](self.data, msg)
                self.assertIsNone(old[b'vTmpDarkAttrs'])
                self.assertEqual(old[b'vDarkAttrs'][1][b'uiAttrId'], 13 if take else 24)

    def test_legacy_paid_first_result_renders_after_recovery(self):
        self.server.artifact['vTmpDarkAttrs'] = [{'uiAttrId': 24, 'uiValue': 951}]
        H.S.repair_first_dark_refine(self.server.artifact)
        panel = self.lua.globals().makePanel(self.form, self.wire(), True, True)
        self.form[b'OnActive'](panel)
        self.form[b'OnBtnCloseClicked'](panel)
        self.assertTrue(panel[b'hidden'])

    def test_native_replacement_comparison_displays_old_and_new_values(self):
        self.server.roll()
        self.server.roll([(13, 595)])
        row = self.wire()
        form = self.lua.eval(b'load')(self.chunks['Form_ArtifactRefineSuccess2'])()
        for field, expected, new in ((b'vDarkAttrs', b'951', False),
                                     (b'vTmpDarkAttrs', b'595', True)):
            cache = self.lua.globals().widget()
            form[b'_RefreshSuccess2Attr'](form, cache, self.lua.table_from([]), row, row[field], new)
            self.assertEqual(cache[b'texts'][b'c_AttriAddNum3'][b'text'], expected)

    def install_result_patch(self):
        self.lua.globals()[b'__worForm1'] = self.form
        self.lua.globals()[b'__worForm2'] = self.lua.eval(b'load')(self.chunks['Form_ArtifactRefineSuccess2'])()
        self.lua.execute(b'''
          require=function(name)
            if name=='UI/ArtifactPrefabs/Form_ArtifactRefineSuccess' then return __worForm1 end
            if name=='UI/ArtifactPrefabs/Form_ArtifactRefineSuccess2' then return __worForm2 end
            error('unexpected module '..name)
          end
        ''')
        self.lua.execute((ROOT/'_tools/artifact_refine_result_patch.lua').read_bytes())

    def test_first_applied_result_corrects_stale_later_roll_flag(self):
        self.server.roll()
        self.install_result_patch()
        panel = self.lua.globals().makePanel(self.form, self.wire(), False, True)
        self.form[b'OnActive'](panel)
        self.assertTrue(panel[b'm_IsFirst'])
        self.assertIsNone(panel[b'__worResultError'])
        self.form[b'OnBtnCloseClicked'](panel)
        self.assertTrue(panel[b'hidden'])

    def test_paid_legacy_first_result_error_is_closable_without_discard(self):
        self.install_result_patch()
        row = self.table({'iItemUid': 1, 'vTmpDarkAttrs': [{'uiAttrId': 24, 'uiValue': 951}]})
        panel = self.lua.globals().makePanel(self.form, row, True, True)
        self.form[b'OnActive'](panel)
        self.assertIsNotNone(panel[b'__worResultError'])
        self.form[b'OnBtnCloseClicked'](panel)
        self.assertTrue(panel[b'hidden'])
        self.assertIsNone(row[b'vDarkAttrs'])
        self.assertEqual(row[b'vTmpDarkAttrs'][1][b'uiValue'], 951)

    def test_comparison_render_failure_does_not_trap_or_choose_result(self):
        self.install_result_patch()
        form = self.lua.globals()[b'__worForm2']
        self.lua.execute(b'__worForm2._ShowSuccess2=function() error("missing comparison data") end')
        row = self.table({'iItemUid': 1, 'vTmpDarkAttrs': [{'uiAttrId': 24, 'uiValue': 951}]})
        panel = self.lua.globals().makePanel(form, row, False, True)
        form[b'OnActive'](panel)
        self.assertIsNotNone(panel[b'__worResultError'])
        form[b'OnBtnCloseClicked'](panel)
        self.assertTrue(panel[b'hidden'])
        self.assertEqual(row[b'vTmpDarkAttrs'][1][b'uiValue'], 951)

    def test_cache_lookup_failure_is_also_closable(self):
        self.server.roll()
        self.install_result_patch()
        panel = self.lua.globals().makePanel(self.form, self.wire(), True, True)
        self.lua.execute(b'mtArtifactData=function() error("artifact cache unavailable") end')
        self.form[b'OnActive'](panel)
        self.assertIsNotNone(panel[b'__worResultError'])
        self.form[b'OnBtnCloseClicked'](panel)
        self.assertTrue(panel[b'hidden'])
        self.assertEqual(self.server.artifact['vDarkAttrs'][0]['uiValue'], 951)

    def test_valid_replacement_keeps_choice_and_patch_is_idempotent(self):
        self.server.roll()
        self.server.roll([(13, 595)])
        self.install_result_patch()
        active = self.form[b'OnActive']
        self.lua.execute((ROOT/'_tools/artifact_refine_result_patch.lua').read_bytes())
        self.lua.globals()[b'__worActive'] = active
        self.assertTrue(self.lua.eval(b'__worForm1.OnActive==__worActive'))
        panel = self.lua.globals().makePanel(self.form, self.wire(), True, True)
        self.form[b'OnActive'](panel)
        self.assertFalse(panel[b'm_IsFirst'])
        self.assertIsNone(panel[b'__worResultError'])
        self.assertEqual(self.server.artifact['vDarkAttrs'][0]['uiValue'], 951)
        self.assertEqual(self.server.artifact['vTmpDarkAttrs'][0]['uiValue'], 595)


if __name__ == '__main__':
    unittest.main(verbosity=2)
