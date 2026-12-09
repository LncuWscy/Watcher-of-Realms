// 阶段49：patch 掉公告发送，绕开 msgid=8 崩溃
//
// 路 B（阶段27 定的方向）：
//   公告请求发送点 = SendCmd_Login_GetBulletin_CS = 0xFCE340
//   函数结尾 = 0xFCE8C0 (ret)
//
// 做法：hook 0xFCE340 入口，把 RIP 直接改成 0xFCE8C0，
//       让函数空转返回、不发任何公告请求。
//       这样客户端不请求 msgid=7，服务端也不回 msgid=8，不崩。
//
// 这是纯运行时 patch，不改 DLL 文件，进程退出即恢复。
// 只影响公告请求，不影响 Auth / CheckUpgrade / 其它消息。
(function () {
  function apply(exportsObj) {
    exportsObj.arm49 = function (enabled) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L49 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L49.push(o); return o; };

      var EN = (enabled !== false && enabled !== 'false' && enabled !== 0);
      var patched = 0;
      globalThis.__STAT49 = function () { return { enabled: EN, patched: patched }; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        var ENTRY = 0xFCE340;
        var EXIT = 0xFCE8C0;

        Interceptor.attach(A(ENTRY), {
          onEnter: function () {
            if (!EN) return;
            patched++;
            // 直接跳到函数结尾的 ret，空转返回
            this.context.rip = A(EXIT);
            L({ k: 'BULLETIN-SKIP', n: patched });
          }
        });
        L({ k: 'hooked', n: 'SendCmd_Login_GetBulletin_CS',
            entry: '0x' + ENTRY.toString(16), exit: '0x' + EXIT.toString(16) });

        out.ok = true;
        out.note = 'armed49 ' + (EN ? 'ENABLED' : 'DISABLED');
        out.log = globalThis.__L49;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L49;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain49 = function () {
      var a = globalThis.__L49 || [];
      globalThis.__L49 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT49 ? globalThis.__STAT49() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
