// 阶段82：观测 CheckUpgrade 发送 + InitGameServer 调用，验证 SBeg=7 后的推进
//
// 同时 hook：
//   1. SendCmd_Login_CheckUpgrade_CS（0xFCDD30）—— 客户端是否发 msgid=5
//   2. InitGameServer（0xFD16E0）—— 是否解析 vConnServer 并连游戏服
//   3. receiveCallback 的 msgid 处理（观测消息分发）
//
// 全部只读观测。
(function () {
  function apply(exportsObj) {
    exportsObj.arm82 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L82 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L82.push(o); return o; };

      var ga = null;
      var cuHit = 0, initGameHit = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. SendCmd_Login_CheckUpgrade_CS
        try {
          Interceptor.attach(A(0xFCDD30), {
            onEnter: function () {
              cuHit++;
              if (cuHit <= 5) L({ k: 'CHECKUPGRADE-SENT', n: cuHit });
            }
          });
          L({ k: 'arm', n: 'CheckUpgrade发送', rva: '0xfcdd30' });
        } catch (e) { L({ k: 'arm-fail', n: 'cu', e: '' + e }); }

        // 2. InitGameServer
        try {
          Interceptor.attach(A(0xFD16E0), {
            onEnter: function () {
              initGameHit++;
              if (initGameHit <= 5) L({ k: 'INIT-GAME-SERVER', n: initGameHit });
            }
          });
          L({ k: 'arm', n: 'InitGameServer', rva: '0xfd16e0' });
        } catch (e) { L({ k: 'arm-fail', n: 'initgame', e: '' + e }); }

        // 3. GetBulletin_SC HandleMessage（确认公告被正确分发）
        // Handler_Login_GetBuuletin_SC.HandleMessage 在 dump.cs 有，但 RVA 需查
        // 用 GetBulletin_SC.Unpack 的调用（0x2E51430）代替，确认 Unpack 被调用
        try {
          Interceptor.attach(A(0x2E51430), {
            onEnter: function () {
              if (initGameHit === 0) {
                L({ k: 'BULLETIN-UNPACK', n: (globalThis.__bu82 = (globalThis.__bu82 || 0) + 1) });
              }
            }
          });
          L({ k: 'arm', n: 'GetBulletin_SC.Unpack', rva: '0x2e51430' });
        } catch (e) { L({ k: 'arm-fail', n: 'bul-unpack', e: '' + e }); }

        out.ok = true;
        out.note = 'armed82';
        out.log = globalThis.__L82;
        globalThis.__STAT82 = function () { return { cu: cuHit, initGame: initGameHit }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L82;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain82 = function () {
      var a = globalThis.__L82 || [];
      globalThis.__L82 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT82 ? globalThis.__STAT82() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
