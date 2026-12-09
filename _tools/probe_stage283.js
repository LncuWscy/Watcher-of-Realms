// 阶段283：Lua 侧真实收到的 msgid 序列（决定性验证）
//
// 【为什么必须做这一步】
//   probe274 已证实：10102 / 22402 / 30602 / 10008 全部进入
//   NetworkUtils.OnGameServerMsgReceive（C# 侧）。
//   但客户端 UI 不动、不发任何 SendMessage_*_GetList。
//
//   下一步必须回答：C# → Lua 的桥有没有把 10102 送过去？
//
//   桥就是 LuaNetworkManager.luaMessageCallback.Invoke
//     RVA 0x205D6E0  Slot 12
//     Invoke(int messageId, SdpString scBytes, int rspCode, SdpString csBytes)
//     x64: rcx=this, rdx=messageId, r8=&scBytes, r9=rspCode, [rsp+0x28]=&csBytes
//
// 【本探针】
//   ① 抓 Invoke 的 messageId 序列 → 看 10102 是否到达 Lua
//   ② 同时抓 HandlerMessage_Role_Init 是否被调（通过 Lua 栈无能为力，
//      所以改抓 CPlayerData 的某个方法；退化为只看 msgid 序列）
//   ③ 记录 scBytes 长度，判断 Lua 是否真的拿到了负载
(function () {
  function apply(exportsObj) {
    exportsObj.arm283 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L283 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L283.push(o); return o; };
      var n = 0;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① luaMessageCallback.Invoke(int messageId, SdpString scBytes, int rspCode, SdpString csBytes)
        Interceptor.attach(A(0x205D6E0), {
          onEnter: function () {
            if (n >= 40) return;
            n++;
            var o = { k: 'LUA', n: n };
            try { o.mid = this.context.rdx.toInt32(); } catch (e) {}
            try { o.code = this.context.r9.toInt32(); } catch (e) {}
            // SdpString& 在 r8：SdpString 内部通常是 {data*, len} 或 {len, data*}
            try {
              var sp = this.context.r8;
              var w0 = sp.readPointer();
              o.sp0 = w0.toString();
              o.lenAt0 = sp.readS32();
              o.lenAt8 = sp.add(8).readS32();
            } catch (e) {}
            L(o);
          }
        });
        L({ k: 'arm', n: 'LuaInvoke@0x205D6E0' });

        // ② luaPendingMessageCallback.Invoke(int messageId, SdpString bytes, int rspCode, uint reqseq)
        Interceptor.attach(A(0x205DB80), {
          onEnter: function () {
            if (n >= 40) return;
            n++;
            var o = { k: 'LUA-PEND', n: n };
            try { o.mid = this.context.rdx.toInt32(); } catch (e) {}
            try { o.code = this.context.r9.toInt32(); } catch (e) {}
            L(o);
          }
        });
        L({ k: 'arm', n: 'LuaPending@0x205DB80' });

        // ③ OnLuaNetworkEventCallback(ReturnMsg) —— LuaNetworkManager 的入口
        Interceptor.attach(A(0x205BEE0), {
          onEnter: function () {
            if (n >= 40) return;
            n++;
            var o = { k: 'CB', n: n };
            try { o.mid = this.context.rcx.readS32(); } catch (e) {}
            L(o);
          }
        });
        L({ k: 'arm', n: 'OnLuaNetCb@0x205BEE0' });

        out.ok = true;
        out.note = 'armed283(Lua 侧 msgid 序列)';
        out.log = globalThis.__L283;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L283;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain283 = function () {
      var a = globalThis.__L283 || [];
      globalThis.__L283 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
