"""Native craft result/cache ordering regression using real shipped Lua and wire data."""
import ast
import copy
from contextlib import nullcontext
import os
from pathlib import Path
import re
import types
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import ROOT, standard_chunk
import artifact_handlers as H
import artifact_proto as P
import gamedata as G
import proto2
from sdp import parse_struct
import test_artifact_dark_refine as server_tests


class ArtifactCraftCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (ROOT/'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
        raw = raw.translate(bytes(i ^ 42 for i in range(256)))
        offsets = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
        cls.chunks = {}
        for start, end in zip(offsets, offsets[1:]):
            name = re.search(rb'/([A-Za-z0-9_]+)\.lua', raw[start+30:start+400])
            if name and name[1] in (b'functions', b'ArtifactData', b'Form_ArtifactBuild',
                                    b'Form_ArtifactSynthetiseEnd'):
                cls.chunks[name[1]] = standard_chunk(raw[start:end])

    def setUp(self):
        self.server = server_tests.ArtifactDarkRefineTests()
        self.server.setUp()
        self.addCleanup(self.server.doCleanups)
        G.add_item(6057, 10000)
        self.lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop() end
          function require() return {} end
          CS=setmetatable({},{__index=function(s)return s end,__call=function(s)return s end})
          Vector3=CS;Vector2=CS;Color=CS;Quaternion=CS
        ''')
        self.lua.eval(b'load')(self.chunks[b'functions'])()
        self.lua.execute(b'''
          function class(n,s)local c={super=s};c.__index=c;c.new=function()return c end;return c end
          function require()return {OnActive=noop}end
          RawInterface=noop;RegisterLuaUI=noop
          function handlerEx(o,k,...)local a={...};return function(...)return o[k](o,table.unpack(a),...)end end
          function string.IsNullOrEmpty(s)return s==nil or s==''end
          local item={m_ItemRes='icon',m_Quality=5,m_mItemName='artifact'}
          local art={m_profession=0,m_HeroExclusive=0,m_LvlUpGroup=1}
          CData_Item={GetValue_ByItemId=function()return item end}
          CData_Artifact={GetValue_ById=function()return art end}
          CData_ArtifactLevelUp={GetValue_ByIdAndArtifactLevel=function()
            return {m_BreakDown={Length=1,[0]={[0]=18,[1]=5}}}end}
          DownloadManager={DownloadFileOnDepends=function()return false end}
          ResourceType={Prefab=1};WwiseMusicPlayer={StartPlayBGM=noop}
          EventDefine={Artifact_Composite=1,Equip_Af_Data_Changed=2,Equip_Af_Decompose_Succeed=3}
          UIDefines={ID_FORM_ARTIFACTSYNTHETISEEND=1}
          function widget()
            local w={nodes={}};w.SetActive=function(s,v)s.active=v end
            w.Valid=function()return true end;w.Find=function()return nil end
            w.SetAtlasSprite=noop;w.SetNativeSize=noop
            function w:GameObject(n)
              if not self.nodes[n]then self.nodes[n]=widget()end;return self.nodes[n]end
            w.Image=w.GameObject;w.Text=w.GameObject;w.RectTransform=w.GameObject
            return w
          end
          function bindResult(p)
            p.m_ContentItems={}
            for i,_ in ipairs(p.m_ItemList)do
              local cache=widget();local main=widget()
              p.m_ContentItems[i]={artifactCache=cache,cache=main}
              p:_OnBindListItem(cache,main,i-1)
            end
          end
          function setup(data,build,result,skip)
            data.m_vArtifacts={};mtArtifactData=function()return data end
            resultPanel=setmetatable({listeners={},PlayAnimation=bindResult,
              AddActiveListener=function(s,id,cb)s.listeners[id]=cb end},{__index=result})
            buildPanel=setmetatable({m_JumpAnim=skip,m_TabIdx=1,m_iBuildId=6057,
              m_BuildEffectAnimation=widget(),m_BuildEffectAnimation_10=widget(),
              _SetEmptyGrayVisible=noop,_SetTargetTabNum=noop,timers={},
              SetTimer=function(s,id,t,cb)s.timers[id]={duration=t,callback=cb}end},{__index=build})
            opened=0
            ShowUI=function(id,rewards)
              opened=opened+1;resultPanel:SetInitParam(rewards);resultPanel:OnActive()end
            EventCenter={Broadcast=function(s,id,arg)
              if id==EventDefine.Artifact_Composite then buildPanel:_OnArtifactCompositeSuccess(arg)end
              if resultPanel.listeners[id]then resultPanel.listeners[id](arg)end
            end}
          end
        ''')
        self.data = self.lua.eval(b'load')(self.chunks[b'ArtifactData'])()
        self.build = self.lua.eval(b'load')(self.chunks[b'Form_ArtifactBuild'])()
        self.result = self.lua.eval(b'load')(self.chunks[b'Form_ArtifactSynthetiseEnd'])()
        self.reset()

    def table(self, value):
        if isinstance(value, dict):
            return self.lua.table_from({k.encode(): self.table(v) for k, v in value.items()})
        if isinstance(value, list):
            return self.lua.table_from([self.table(v) for v in value])
        return value.encode() if isinstance(value, str) else value

    def reset(self, skip=True):
        self.lua.globals().setup(self.data, self.build, self.result, skip)

    def craft(self, count=1, same=False):
        ctx = {'cs': proto2.enc_wrap(21863, {'iFragmentItem':6057,'iCostNum':40*count})}
        before = len(G.artifacts())
        with patch.object(H.SY, 'composite_pick', return_value=200101) if same else nullcontext():
            body, _ = H.h_composite(ctx)
        fields, used = parse_struct(body)
        self.assertEqual(used, len(body))
        rows = next(f for f in fields[0].value if f.tag == 0).value[1]
        rewards = [{('iID','iNum','iParam')[f.tag]:int(f.value) for f in row.value} for row in rows]
        made = G.artifacts()[before:]
        self.assertEqual(len(made), count)
        self.assertEqual(len(rewards), count)
        return ctx, self.table({'vReward':rewards}), made

    def push(self, made):
        fields, used = parse_struct(P.push_update(made))
        rows = next(f for f in fields[0].value if f.tag == 0).value[1]
        names = ('iItemUid','iItemId','iStageLvl','iLevel','iHeroId')
        wire = [{names[f.tag]:int(f.value) for f in row.value if f.tag < 5} for row in rows]
        self.data[b'Push_UpdateArtifactData'](self.data, self.table({'vArtifacts':wire}))

    def reply(self, rewards):
        self.data[b'_HandlerMessage_Artifact_Composite_SC'](self.data, rewards)

    def finish_animation(self):
        self.lua.globals()[b'buildPanel'][b'timers'][b'_PlayBuildAnimation'][b'callback']()

    def sold(self):
        rows = self.lua.globals()[b'resultPanel'][b'm_ContentItems']
        return [rows[i][b'artifactCache'][b'nodes'][b'c_SellStatus'][b'active']
                for i in range(1, len(rows)+1)]

    def test_old_order_reproduces_sold_badge_despite_persisted_artifact(self):
        _, rewards, made = self.craft()
        self.reply(rewards)
        self.assertEqual(self.sold(), [True])
        self.push(made)
        self.assertEqual(self.sold(), [True])
        self.assertIs(H.S.by_uid(made[0]['iItemUid']), made[0])

    def test_old_order_can_also_fail_if_inventory_is_later_than_animation(self):
        self.reset(skip=False)
        _, rewards, made = self.craft(10)
        self.reply(rewards)
        self.finish_animation()
        self.push(made)
        self.assertEqual(self.sold(), [True]*10)

    def test_pre_push_renders_all_batch_sizes_and_both_animation_modes(self):
        for count in (1, 5, 10, 37, 50):
            for skip in (True, False):
                with self.subTest(count=count, skip=skip):
                    self.reset(skip)
                    _, rewards, made = self.craft(count)
                    self.push(made)
                    self.reply(rewards)
                    if not skip:
                        self.assertEqual(self.lua.globals()[b'opened'], 0)
                        self.finish_animation()
                    self.assertEqual(self.lua.globals()[b'opened'], 1)
                    self.assertEqual(self.sold(), [False]*count)

    def test_pre_push_does_not_skip_native_reveal_animation(self):
        for count in (1, 10):
            self.reset(skip=False)
            _, rewards, made = self.craft(count)
            self.push(made)
            self.reply(rewards)
            panel = self.lua.globals()[b'buildPanel']
            self.assertEqual(panel[b'timers'][b'_PlayBuildAnimation'][b'duration'], 2 if count==1 else 3.3)
            effect = b'm_BuildEffectAnimation' if count==1 else b'm_BuildEffectAnimation_10'
            self.assertTrue(panel[effect][b'active'])
            self.finish_animation()
            self.assertFalse(panel[effect][b'active'])
            self.assertEqual(self.sold(), [False]*count)

    def test_native_uid_helper_resolves_duplicate_results_independently(self):
        _, rewards, made = self.craft(50, same=True)
        self.push(made)
        self.reply(rewards)
        rows = self.lua.globals()[b'resultPanel'][b'm_ItemList']
        self.assertEqual({rows[i][b'iItemUid'] for i in range(1,51)}, {a['iItemUid'] for a in made})
        self.assertEqual(self.sold(), [False]*50)

    def test_really_removed_artifact_still_shows_sold_after_rebind(self):
        _, rewards, made = self.craft()
        self.push(made)
        self.reply(rewards)
        self.data[b'm_vArtifacts'] = self.table([])
        self.lua.globals().bindResult(self.lua.globals()[b'resultPanel'])
        self.assertEqual(self.sold(), [True])

    def test_legacy_artifacts_and_material_deduction_are_unchanged(self):
        legacy = copy.deepcopy(G.artifacts()[0])
        before = G.item_count(6057)
        ctx, rewards, made = self.craft(37)
        self.push(made)
        self.reply(rewards)
        self.assertEqual(G.artifacts()[0], legacy)
        self.assertEqual(G.item_count(6057), before-1480)
        self.assertEqual([op for op,_,_ in H.pushes(21863,ctx)], [20152,20007])
        self.assertEqual(H.pushes(21863,ctx), [])

    def transport(self, ctx, rewards, made, op=21863):
        path = Path(os.environ.get('WOR_CRAFT_TRANSPORT', str(ROOT/'_tools/dualsrv_spawn.py')))
        tree = ast.parse(path.read_text(encoding='utf-8-sig'))
        nodes = list(ast.walk(tree))
        pre = next(n for n in nodes if isinstance(n, ast.If) and '_guild_quest_pre' in ast.unparse(n.test)
                   and '_HANDLERS' in ast.unparse(n.test))
        post = next(n for n in nodes if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id=='_pushes' for t in n.targets)
                    and '_prepushes' in ast.unparse(n.value))
        ordered = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name=='_ordered_action_pushes')
        sent, calls = [], []
        def pushes(hc, msgid):
            calls.append(msgid)
            return H.pushes(msgid, hc)
        def send(value):
            pop, body = value
            sent.append(pop)
            if pop==20152:
                self.push(made)
            return b''
        env = dict(msgid=op,_guild_quest_pre=False,_prepushes=None,_hc=ctx,
                   _HANDLERS=types.SimpleNamespace(post_push=pushes),handler_ctx=lambda:ctx,
                   _send_body=send,build_rsp=lambda op,b:(op,b),log=lambda *a:None,GAME_PORT=0)
        for statements in ([ordered, pre], [post]):
            exec(compile(ast.fix_missing_locations(ast.Module(body=statements,type_ignores=[])),str(path),'exec'),env)
            if statements[0] is ordered:
                sent.append(op+1)
                self.reply(rewards)
        for pop,body,_ in env['_pushes']:
            send((pop,body))
        return sent, calls

    def test_actual_transport_pre_pushes_before_reply_and_consumes_queue_once(self):
        ctx, rewards, made = self.craft(37)
        sent, calls = self.transport(ctx,rewards,made)
        self.assertLess(sent.index(20152),sent.index(21864))
        self.assertEqual(sent.count(20152),1)
        self.assertEqual(calls,[21863])
        self.assertEqual(self.sold(),[False]*37)

    def test_unrelated_action_is_not_added_to_pre_push(self):
        ctx, rewards, made = self.craft()
        sent, calls = self.transport(ctx,rewards,made,op=21861)
        self.assertEqual(sent,[21862,20152,20007])
        self.assertEqual(calls,[21861])

    def test_native_result_does_not_refresh_on_late_inventory_push(self):
        _, rewards, made = self.craft()
        self.reply(rewards)
        listeners = self.lua.globals()[b'resultPanel'][b'listeners']
        self.assertIsNone(listeners[2])
        self.assertIsNotNone(listeners[3])
        self.push(made)
        self.assertEqual(self.sold(),[True])


if __name__=='__main__':
    unittest.main(verbosity=2)
