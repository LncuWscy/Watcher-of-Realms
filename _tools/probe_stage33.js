// 阶段33：确认 C# 分派表是否真的被使用 —— 枚举 DisPatch 注册了哪些 msgid
//
// 阶段16/18 的事实：
//   * 崩溃批次里，0x294EE30 RspProto.Unpack / 0x1CCEFF0 DisPatchSdpRet /
//     0x17ED9A0 / 0x2E51430 全部零命中。
//   * 但 Auth_SC 是**正常处理**的（客户端有反应、上报正常、状态推进）。
//
// 矛盾点：Auth_SC 的 handler 是 LoginServerMessageHandlerFamily.Handler_Login_Auth_SC，
// 它靠 [MessageHandlerAttribute] 注册进 DisPatch.m_dicEvents。
// 既然 Auth 被处理了，DisPatch 必然被调用过 —— 除非 Auth 走的是别的路。
//
// 本探针直接验证「DisPatch 到底有没有被用」：
//   Q1 AddAllMessageHandlers<LoginTcpSocket>(0x1CCEE30) 是否被调用？
//   Q2 AddSdpEvent(0xE110F0) 注册了哪些 msgid？
//   Q3 DisPatchSdpRet<LoginTcpSocket>(0x1CCEFF0) 是否被调用、传的什么 msgid？
//   Q4 对照：Handler_Login_Auth_SC.HandleMessage(0xFD0CD0) 是否被调用？
// 只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm33 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L33 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L33.push(o); return o; };
      var reg = {};
      globalThis.__REG33 = reg;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // Q1: 批量注册入口
        Interceptor.attach(A(0x1CCEE30), {
          onEnter: function (args) {
            try {
              L({ k: 'AddAll', family: args[0].toString() });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'AddAllMessageHandlers<LoginTcpSocket>', rva: '0x1CCEE30' });

        // Q2: 逐条注册（ecx=iMsgID, rdx=callback）
        Interceptor.attach(A(0xE110F0), {
          onEnter: function (args) {
            try {
              var id = args[1].toInt32();
              if (!reg[id]) { reg[id] = 1; L({ k: 'REG', msgid: id }); }
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'AddSdpEvent', rva: '0xE110F0' });

        // Q3: 分发入口（ecx=iMsgID, rdx=ReturnMsg*, r8=?）
        Interceptor.attach(A(0x1CCEFF0), {
          onEnter: function (args) {
            try {
              L({ k: 'DISPATCH', msgid: args[0].toInt32(),
                  registered: !!reg[args[0].toInt32()] });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'DisPatchSdpRet<LoginTcpSocket>', rva: '0x1CCEFF0' });

        // Q4: Auth handler（必然会话命中，作对照）
        Interceptor.attach(A(0xFD0CD0), {
          onEnter: function () { L({ k: 'AUTH-handler' }); }
        });
        L({ k: 'arm', n: 'Handler_Login_Auth_SC.HandleMessage', rva: '0xFD0CD0' });

        out.ok = true;
        out.note = 'armed33';
        out.log = globalThis.__L33;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L33;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain33 = function () {
      var a = globalThis.__L33 || [];
      globalThis.__L33 = [];
      var keys = [], r = globalThis.__REG33 || {};
      for (var k in r) keys.push(parseInt(k, 10));
      keys.sort(function (x, y) { return x - y; });
      return JSON.stringify({ log: a, registered: keys, has8: !!r[8] });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
