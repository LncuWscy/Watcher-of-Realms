// 阶段52：在 SendData 层拦掉 msgid=7（最底层、最可靠）
//
// 阶段51 已确认：msgid=7 的发送经过 MUFNetworkUtils.SendData<T>(0x2172CE0)，
//   返回地址 GA+0xFCE8A7（SendCmd_Login_GetBulletin_CS 内部 0xFCE8A2 call 之后）。
//
// 阶段49/50 失败原因：patch 0xFCE340 入口跳 ret 没生效（该函数被 jmp 进入，
//   Interceptor 可能没拦到入口，或函数被内联）。
//
// 最可靠的拦法：在 SendData(0x2172CE0) 入口，当 uiMsgID(edx) == 7 时，
//   直接把 RIP 指向函数结尾的 ret，让它空转返回。
//   SendData 是所有消息发送的必经底层，在这里拦 = 100% 拦掉公告。
//
// 需要先找 SendData 的返回序列地址。
(function () {
  function apply(exportsObj) {
    exportsObj.arm52 = function (exitRva) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L52 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L52.push(o); return o; };

      var EXIT = parseInt(exitRva || '0x2172F95', 16);
      var patched = 0;
      globalThis.__STAT52 = function () { return { patched: patched, exit: '0x' + EXIT.toString(16) }; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0x2172CE0), {
          onEnter: function (args) {
            try {
              var msgid = args[1].toInt32();
              if (msgid === 7) {
                patched++;
                this.context.rip = A(EXIT);
                L({ k: 'SEND7-BLOCKED', n: patched, exit: '0x' + EXIT.toString(16) });
              }
            } catch (e) { L({ k: 'err', e: '' + e }); }
          }
        });
        L({ k: 'hooked', n: 'SendData(拦 msgid=7)', rva: '0x2172CE0', exit: '0x' + EXIT.toString(16) });

        out.ok = true;
        out.note = 'armed52 exit=0x' + EXIT.toString(16);
        out.log = globalThis.__L52;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L52;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain52 = function () {
      var a = globalThis.__L52 || [];
      globalThis.__L52 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT52 ? globalThis.__STAT52() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
