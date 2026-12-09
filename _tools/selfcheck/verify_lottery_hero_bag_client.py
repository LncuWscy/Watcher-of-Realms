"""Execute shipped Lua for overflow display, draw callbacks, claim and dismissal."""
from pathlib import Path
import os
import re
import sys
import tempfile
import subprocess
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if os.environ.get('WOR_LUA_TEST_DEPS'):
    sys.path.insert(0, os.environ['WOR_LUA_TEST_DEPS'])
sys.path.insert(0, str(ROOT / '_tools'))
sys.path.insert(0, str(ROOT / 'WOR_Offline/server'))
from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import standard_chunk
from lua53_dis import Reader, constant
import hero_dismiss_patch


def function_chunk(chunk, first_line):
    """Load a native leaf prototype without executing unrelated Unity helpers."""
    r = Reader(chunk)
    header = r.take(33)
    r.take(1)
    found = []

    def proto():
        start = r.pos
        r.string(8)
        first = r.uint(4)
        r.take(7)
        r.take(r.uint(4) * 4)
        for _ in range(r.uint(4)):
            constant(r, 8, 8, 8)
        nup = r.uint(4)
        r.take(nup * 2)
        for _ in range(r.uint(4)):
            proto()
        r.take(r.uint(4) * 4)
        for _ in range(r.uint(4)):
            r.string(8)
            r.take(8)
        for _ in range(r.uint(4)):
            r.string(8)
        if first == first_line:
            found.append(header + bytes([nup]) + chunk[start:r.pos])

    proto()
    assert len(found) == 1
    return found[0]


def modules():
    raw = (ROOT / 'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
    raw = raw.translate(bytes(i ^ 42 for i in range(256)))
    starts = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
    wanted = {b'LotteryHeroBagData', b'ItemData', b'Form_Lottery',
              b'HeroDataEx_CharactorMain', b'FunctionData', b'ActivityData_FuncEntranceControl',
              b'functions', b'Form_HeroBag'}
    result = {}
    for start, end in zip(starts, starts[1:]):
        match = re.search(rb'/([^/]+)\.lua', raw[start + 30:start + 500])
        if match and match[1] in wanted:
            result[match[1]] = standard_chunk(raw[start:end])
    assert set(result) == wanted
    return result


def main():
    with tempfile.TemporaryDirectory(prefix='wor_native_lottery_') as folder:
        os.environ['WOR_SAVE_PATH'] = str(Path(folder) / 'save.json')
        import gamedata as G
        import gacha
        import hero_bag
        import item_handlers
        import lottery_hero_bag
        import func_unlock
        import proto2
        import state
        from sdp import parse_struct
        G._D = G._defaults()
        state.reset()
        lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        lua.execute(b'''
        function noop() end
        function class(name,super)
          local t={super=super}; t.__index=t
          t.new=function() return setmetatable({},t) end
          return t
        end
        function require() return {RELATE_FORM_TAG={}} end
        RawInterface=noop; RegisterLuaUI=noop
        CS={UnityEngine={PlayerPrefs={}}}
        MTTD={ActivityType_FuncEntranceControl=34}
        CurrencyType=setmetatable({}, {__index=function(_,k) return k end})
        ResourceType={UI=1}
        ItemType={HeroClip=4,All=-1}
        table.getn=function(t) return #t end
        table.empty=function(t) return not t or not next(t) end
        table.Valueof=function(t,k) return t[k] end
        table.indexof=function(t,k) for i,v in ipairs(t) do if v==k then return i end end end
        table.unserialize=function(s) return assert(load('return '..s))() end
        itemCfg={}; heroCfg={}
        log={warn=function(s) error(s) end}
        ''')
        native = modules()
        lua.globals().string.split = lua.eval(b'load')(function_chunk(native[b'functions'], 2807))
        assert len(lua.globals().string.split(b'', b';')) == 0
        for name in (b'ItemData', b'LotteryHeroBagData', b'Form_Lottery',
                     b'HeroDataEx_CharactorMain', b'FunctionData', b'ActivityData_FuncEntranceControl'):
            lua.globals()[b'native' + name] = lua.eval(b'load')(native[name])()

        def lt(value):
            if isinstance(value, dict):
                return lua.table_from({k.encode() if isinstance(k, str) else k: lt(v)
                                       for k, v in value.items() if v is not None})
            if isinstance(value, (list, tuple)):
                return lua.table_from([lt(v) for v in value])
            return value.encode() if isinstance(value, str) else value

        def wire(raw):
            def value(f):
                if f.typ == 7:
                    return decode(f.value)
                if f.typ == 5:
                    return [value(v) for v in f.value[1]]
                if f.typ == 6:
                    entries = f.value[1]
                    return {value(k): value(v) for k, v in zip(entries[::2], entries[1::2])}
                return f.value

            def decode(fields):
                return {f.tag: value(f) for f in fields}
            return decode(parse_struct(raw)[0][0].value)

        with patch.object(hero_bag, 'get_capacity', return_value=0), patch('quest_taps.emit'):
            result = gacha.draw(2, 10, free=True)
        assert result['ok'] and not G.heroes()
        item_ids = {int(i) for i, n in result['items'] if n > 0}
        import cfg469
        import hero_cfg
        for iid in item_ids:
            base = lottery_hero_bag.card_base(iid)
            lua.globals().itemCfg[iid] = lt({'m_ItemType': 4, 'm_HeroID': base,
                                            'm_Quality': (cfg469.item(iid) or {})['quality']})
            hero = hero_cfg._unit()[base]
            lua.globals().heroCfg[base] = lt({**hero, 'm_FactionKing': 0,
                                             'm_OnShowFactionMember': [101], 'm_Profession': 1})
        lua.execute(b'''
        items=nativeItemData; items.m_Items={}; items.m_TimeItems={}
        items.GetItemCfgById=function(self,id) return itemCfg[id] end
        mtItemData=function() return items end
        heroClass=nativeHeroDataEx_CharactorMain
        hero=setmetatable({}, {__index=heroClass})
        hero.GetHeroCfg=function(self,id) return heroCfg[id] end
        hero.BNewHeroCard=function() return false end
        mtHeroData=function() return hero end
        mtStageData=function() return {IsStagePass=function() return false end} end
        CData_CommonConfig={GetValue_ByConfig=function(_,key)
          return {GetError=function() return false end,m_Paramter='1001009'} end}
        string.IsNullOrEmpty=function(s) return not s or s=='' end
        mtActivityData=function() return {
          ConvertOnShowFactionMember=function(_,v) return v end,
          ConvertFactionKing=function(_,v) return v end} end
        ''')
        for iid in item_ids:
            lua.globals()[b'items']._RefreshItem(lua.globals()[b'items'],
                                            lt({'iItemId': iid, 'iNum': G.item_count(iid)}))
        bag = lua.globals().nativeLotteryHeroBagData
        assert bag.GetHeroClipNum(bag) == 10
        stored = bag.GetTempHeroes(bag)
        assert sum(int(v[b'num']) for v in stored.values()) == 10
        print('PASS original ItemData -> LotteryHeroBagData displays all 10 overflow heroes')

        packet = wire(gacha.sc_random(result))
        rewards = [dict(iID=row[0], iNum=row[1], iParam=row[2]) for row in packet[0]]
        lua.globals().summonRewards = lt(rewards)
        lua.execute(b'''
        ItemQuality={Blue=3,Orange=5,Red=6}
        lottery=nativeForm_Lottery.new()
        lottery.m_LotteryId=2
        lottery._CheckGetRepeatHeroCanAwakened=noop
        lottery.m_HideClick={SetActive=noop}
        lottery.SetPlayStatus=noop; lottery.CheckLeftTabRedPoint=noop
        lottery:_LoterySuccessHandler(summonRewards)
        assert(#lottery.m_HeroList==10 and #lottery.m_HeroUid==10)
        for _,uid in ipairs(lottery.m_HeroUid) do assert(uid==0) end
        ''')
        print('PASS original draw callback accepts all flip cards with explicit UID zero')

        lua.execute(b'''
        captured=nil
        MTTDProto={Cmd_Item_UseHero_CS=function() return {} end}
        mtNetworkManager=function() return {SendGameMessageAsync=function(self,msg,cb) captured=msg;pendingCallback=cb end} end
        ''')
        first = stored[1]
        bag.SendMessage_Item_UseHero(bag, lt([{'id': int(first[b'id']), 'num': 1}]), None)
        cost = lua.globals().captured[b'vCost'][1]
        ctx = {'cs': proto2.enc_wrap(10315, {'vCost': [{'iID': int(cost[b'iID']),
                         'iNum': int(cost[b'iNum']), 'iParam': int(cost[b'iParam'])}]})}
        with patch.object(hero_bag, 'get_capacity', return_value=1):
            lottery_hero_bag.h_claim(ctx)
        assert not ctx.get('response_code') and len(G.heroes()) == 1
        for op, body, label in item_handlers.pushes(10315, ctx):
            if op == 20007:
                for row in wire(body)[0]:
                    lua.globals()[b'items']._RefreshItem(lua.globals()[b'items'],
                                                    lt({'iItemId': row[0], 'iNum': row[1]}))
        assert bag.GetHeroClipNum(bag) == 9
        print('PASS original claim request reaches 10315 and reduces native storage to 9')

        lua.execute(b'MTTDProto.Cmd_Item_FiredHero_CS=function()return {}end')
        selected = bag.GetTempHeroes(bag)[1]
        iid = int(selected[b'id']) + 18000
        lua.globals().bagData = bag
        lua.globals().selectedHero = selected
        lua.globals().resetLayoff = lua.eval(b'load')(function_chunk(native[b'Form_HeroBag'], 501))
        lua.globals().openLayoff = lua.eval(b'load')(function_chunk(native[b'Form_HeroBag'], 322))
        lua.execute(b'''
        table.clear=function(t)for k in pairs(t)do t[k]=nil end end
        mtLotteryHeroBagData=function()return bagData end
        DownloadManager={DownloadFileOnDepend=function()return true end}
        UIDefines={ID_FORM_HEROBAGLAYOFF=1}
        ShowUI=function(id,rows,cb) parentSuccess=cb end
        panel={m_ToBagHeroes={selectedHero},m_TempHeroes={},m_GridScrollView={},
          ResetStarSelect=noop,ResetLayOffList=resetLayoff,
          _TempGridForceUpdate=function(self)self.tempRefresh=(self.tempRefresh or 0)+1 end,
          _ToBagGridForceUpdate=function(self)self.selectedRefresh=(self.selectedRefresh or 0)+1 end}
        openLayoff(panel)
        invoke_s=function(cb,...)if cb then return cb(...)end end
        ''')
        callback = lua.eval(b'function()parentSuccess(true)end')
        bag.SendMessage_FireHero(bag, lt([{'iID': iid, 'iNum': 1}]), callback)
        selected_cost = lua.globals().captured[b'vCost'][1]
        ctx = {'cs': proto2.enc_wrap(10325, {'vCost': [{
            'iID': int(selected_cost[b'iID']), 'iNum': int(selected_cost[b'iNum'])}]})}
        import hero_growth
        price = dict(hero_growth._layoff_prices(lottery_hero_bag.card_base(iid)))
        balances = {key: G.item_count(key) for key in price}
        heroes_before = len(G.heroes())
        lottery_hero_bag.h_dismiss(ctx)
        assert not ctx.get('response_code')
        assert len(G.heroes()) == heroes_before
        for key, value in price.items():
            assert G.item_count(key) == balances[key] + value
        for op, body, label in item_handlers.pushes(10325, ctx):
            if op == 20007:
                for row in wire(body)[0]:
                    lua.globals()[b'items']._RefreshItem(lua.globals()[b'items'],
                        lt({'iItemId': row[0], 'iNum': row[1]}))
        assert bag.GetHeroClipNum(bag) == 8
        lua.execute(b'''
        pendingCallback()
        assert(next(panel.m_ToBagHeroes)==nil and panel.tempRefresh==1 and panel.selectedRefresh==1)
        local visible=0;for _,row in pairs(panel.m_TempHeroes)do visible=visible+row.num end
        local expected=0;for _,row in pairs(bagData:GetTempHeroes())do
          local q=hero:GetHeroCfg(row.id).m_Quality
          if q>0 and q<5 then expected=expected+row.num end
        end
        assert(visible==expected, 'active panel must use updated inventory during success')
        ''')
        print('PASS native dismissal request -> server -> item push refreshes storage 9 to 8 and grants exact price')
        print('PASS native active panel callback rebuilds rows and clears selection without leaving menu')

        assert not lua.globals().hero.IsLayOffHeroTurnOn(lua.globals().hero)
        assert lua.execute(hero_dismiss_patch.LUA.encode()) == b'patched=hero-dismiss-open'
        assert lua.globals().hero.IsLayOffHeroTurnOn(lua.globals().hero)
        assert lua.execute(hero_dismiss_patch.LUA.encode()) == b'state=already'
        print('PASS backpack dismissal opens without any cleared stage; patch is idempotent')

        lua.globals().funcText = func_unlock.client_param_lua([69, 134]).encode()
        lua.execute(b'''
        fn=nativeFunctionData
        activity=nativeActivityData_FuncEntranceControl
        activity.m_ActData34={ClientParamLua=funcText}
        mtTimeData=function() return {
          GetServerTimesByStrYMDHMS=function(_,s) return s:sub(1,4)=='2020' and 0 or 2000 end,
          GetServerTimeS=function() return 1000 end} end
        mtFunctionData=function() return fn end
        mtActivityData=function() return activity end
        activity:__ParseSelfData()
        assert(fn:_CheckTimelineWithCondition(69)==true)
        assert(fn:_CheckTimelineWithCondition(134)==true)
        ''')
        print('PASS original activity parser and unlock conditions accept both unconditional switches')


class NativeLotteryBagContractTests(unittest.TestCase):
    def test_native_claim_and_dismissal_roundtrip_in_separate_process(self):
        dependencies = [p for p in sys.path if Path(p, 'lupa').is_dir()]
        command = ('import sys;sys.path[:0]=' + repr(dependencies + [str(Path(__file__).parent)]) +
                   ';from verify_lottery_hero_bag_client import main;main()')
        result = subprocess.run([sys.executable, '-X', 'utf8', '-c', command], capture_output=True)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode('utf8', 'replace'))
        self.assertIn(b'native dismissal request', result.stdout)


if __name__ == '__main__':
    main()
