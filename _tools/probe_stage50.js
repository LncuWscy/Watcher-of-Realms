// 阶段50：hook SendData 看 msgid=7 到底从哪条路径发出
//
// 关键发现（阶段49）：
//   patch 掉 SendCmd_Login_GetBulletin_CS(0xFCE340) 后，msgid=7 仍然发出。
//   说明公告请求有另一条发送路径，或者发送发生在 patch 生效前。
//
// MUFNetworkUtils.SendData<T>(socket, uiMsgID, sdpMsg, packReliType)
//   0x2172CE0，edx = uiMsgID，r8 = sdpMsg
//   这是所有消息发送的底层。hook 它，按 uiMsgID 记录每次发送。
//
// 同时保留跳过公告的 patch，看 msgid=7 是否还经过这里。
(function () {
  function apply(exportsObj) {
    exportsObj.arm50 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L50 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L50.push(o); return o; };

      var sends = {};
      globalThis.__STAT50 = function () { return sends; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1) 底层 SendData，记录所有 msgid
        Interceptor.attach(A(0x2172CE0), {
          onEnter: function (args) {
            try {
              var msgid = args[1].toInt32();   // edx = uiMsgID
              sends[msgid] = (sends[msgid] || 0) + 1;
              L({ k: 'SENDDATA', msgid: msgid, n: sends[msgid],
                  socket: args[0].toString() });
            } catch (e) { L({ k: 'senddata-err', e: '' + e }); }
          }
        });
        L({ k: 'hooked', n: 'MUFNetworkUtils.SendData<T>', rva: '0x2172CE0' });

        // 2) 跳过公告发送（保留 patch）
        Interceptor.attach(A(0xFCE340), {
          onEnter: function () {
            this.context.rip = A(0xFCE8C0);   // 跳到 ret
            L({ k: 'BULLETIN-SKIP' });
          }
        });
        L({ k: 'hooked', n: 'SendCmd_Login_GetBulletin_CS(skip)', rva: '0xFCE340' });

        out.ok = true;
        out.note = 'armed50';
        out.log = globalThis.__L50;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L50;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain50 = function () {
      var a = globalThis.__L50 || [];
      globalThis.__L50 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT50 ? globalThis.__STAT50() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
