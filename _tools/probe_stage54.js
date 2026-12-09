// 阶段54：Auth_SC 之后直接触发 CheckUpgrade，完全绕开公告
//
// 最终方案（基于十轮分析）：
//   回公告(8) = 必崩（堆损坏，无论内容）
//   不回公告 = 客户端卡在 Auth→公告循环
//   → 唯一出路：客户端不发公告、直接发 CheckUpgrade。
//
// LoginUtility.LoginCheckUpgradeCS(Action<bool>*) = 0xD3D090
//   反汇编确认：
//     D3D09A mov rdi,rcx        ; rdi = 回调
//     D3D188 mov [r8],rdi       ; 存回调到静态槽（NULL 安全）
//     D3D20E xor edx,edx        ; packReliType=0
//     D3D21A jmp 0xFCDD30       ; 跳 SendCmd_Login_CheckUpgrade_CS
//   传 NULL 回调 → 同步发送 CheckUpgrade_CS，不依赖公告。
//
// 做法：hook Auth_SC 被处理完的时机（HandleMessage 返回后），
//       延迟一小段（等客户端状态就绪），调用 LoginCheckUpgradeCS(NULL)。
//
// 触发时机：用 RPC fireNow() 由 Python 侧在收到 Auth 后主动调用。
// 本探针只提供 fireNow 入口，不自动触发。
(function () {
  function apply(exportsObj) {
    exportsObj.arm54 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L54 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L54.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };
        var cuAddr = A(0xD3D090);

        var fired = 0;

        globalThis.__fireNow = function () {
          try {
            var f = new NativeFunction(cuAddr, 'void', ['pointer']);
            f(ptr(0));   // NULL 回调 → 同步路径
            fired++;
            L({ k: 'fireNow', ok: 1, fired: fired });
            return JSON.stringify({ ok: true, fired: fired });
          } catch (e) {
            L({ k: 'fireNow', ok: 0, e: '' + e });
            return JSON.stringify({ ok: false, e: '' + e });
          }
        };

        // 同时观察 CheckUpgrade_CS 是否真的发出（hook SendCmd_Login_CheckUpgrade_CS = 0xFCDD30）
        try {
          Interceptor.attach(A(0xFCDD30), {
            onEnter: function () {
              L({ k: 'CheckUpgradeCS-sent', tms: Date.now() - T0 });
            }
          });
          L({ k: 'arm', n: 'SendCmd_Login_CheckUpgrade_CS', rva: '0xFCDD30' });
        } catch (e) { L({ k: 'err', w: 'cu-send', e: '' + e }); }

        out.ok = true;
        out.note = 'armed54';
        out.log = globalThis.__L54;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L54;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain54 = function () {
      var a = globalThis.__L54 || [];
      globalThis.__L54 = [];
      return JSON.stringify({ log: a });
    };

    exportsObj.fireNow = function () {
      if (!globalThis.__fireNow) return JSON.stringify({ ok: false, e: 'not armed' });
      return globalThis.__fireNow();
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
