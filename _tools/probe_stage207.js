// 阶段207：MUF 网络栈状态 —— 消息为什么被 blocked
//
// 【Player.log 铁证】
//   SendGameMessage 10007 was blocked!
//   （重复 4 次，正好对应服务端每 6 秒收到一次 10007）
//
// 【静态定位】
//   NetworkBridgeImp.SendGameData (0x2212840)
//     0x22128D2  call 0x2ED9CB0   Singleton<T>.get_Instance
//     0x22128EB  call 0x1534B50   com.muf.net.client.mfw.NetSession.GetNetClient
//     0x221290C  call r8          ★ 虚调用（IsConnected / CanSend）
//     0x221290F  test al, al
//     0x2212911  je 0x221295C     ★ al==0 → 直接 return（消息丢弃）
//     0x2212957  call 0x1B0AAD0   MUF.Battle.BattleNetworkManager.SendData
//
//   => MUF 通道没连上，所以 SendGameData 直接丢弃。
//      而 MUF 的连接依赖服务端在某处下发 MUF 端口/配置。
//
// 本探针：
//   ① 在 0x221290F 读 al，确认到底是不是 0（是不是这条路径丢的）
//   ② 挂 NetSession.GetNetClient 看是否被调、返回值是否为空
//   ③ 挂 BattleNetworkManager.SendData 看有没有真正走到发送
(function () {
  function apply(exportsObj) {
    exportsObj.arm207 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L207 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L207.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var c = { chk: 0, blocked: 0, passed: 0, getcli: 0, getcliNull: 0, snd: 0 };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① al 判定点
        try {
          Interceptor.attach(A(0x221290F), {
            onEnter: function () {
              c.chk++;
              var al = -1;
              try { al = this.context.rax.and(0xff).toInt32(); } catch (e) {}
              if (al) c.passed++; else c.blocked++;
              if (c.chk <= 10) L({ k: 'CAN-SEND', n: c.chk, al: al,
                blocked: (al === 0), tid: tid() });
            }
          });
          L({ k: 'arm', n: 'CHK@0x221290F' });
        } catch (e) { L({ k: 'arm-fail', n: 'chk', e: '' + e }); }

        // ② GetNetClient
        try {
          Interceptor.attach(A(0x1534B50), {
            onEnter: function () { c.getcli++; },
            onLeave: function (retval) {
              var isnull = false;
              try { isnull = retval.isNull(); } catch (e) {}
              if (isnull) c.getcliNull++;
              if (c.getcli <= 6) L({ k: 'GETCLIENT', n: c.getcli,
                retNull: isnull });
            }
          });
          L({ k: 'arm', n: 'GETCLIENT@0x1534B50' });
        } catch (e) { L({ k: 'arm-fail', n: 'getcli', e: '' + e }); }

        // ③ MUF SendData
        try {
          Interceptor.attach(A(0x1B0AAD0), {
            onEnter: function () {
              c.snd++;
              if (c.snd <= 6) L({ k: 'MUF-SEND', n: c.snd, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'MUF-SEND@0x1B0AAD0' });
        } catch (e) { L({ k: 'arm-fail', n: 'snd', e: '' + e }); }

        out.ok = true;
        out.note = 'armed207(MUF 通道阻塞判定)';
        out.log = globalThis.__L207;
        globalThis.__STAT207 = function () {
          return { chk: c.chk, blocked: c.blocked, passed: c.passed,
                   getcli: c.getcli, getcliNull: c.getcliNull, mufSnd: c.snd };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L207;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain207 = function () {
      var a = globalThis.__L207 || [];
      globalThis.__L207 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT207 ? globalThis.__STAT207() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
