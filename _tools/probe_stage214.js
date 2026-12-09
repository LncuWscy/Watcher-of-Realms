// 阶段214：10008 是否真的写出 + 客户端有没有收到
//
// 【已知】
//   probe211: Exchange_SessionKey_SC 的 Unpack(0x2E54740) 与
//             handler(0x11D9A50) 双双零命中
//   服务端日志: "-> Exchange_SessionKey_SC 明文25B 帧29B(明文模式)" 每次都打
//
// 所以要么：
//   A) 帧写了但客户端 socket 没收到（发送侧问题）
//   B) 客户端收到但 Net 层没把它当游戏消息（msgid/帧判断）
//   C) 客户端收到并处理了，但走的是另一条代码路径（不是 0x2E54740）
//
// 本探针：
//   ① 挂 NetTcpSocket.SendData(0x2201EF0) 记录服务端→客户端的 msgid 序列
//      （注意这是客户端进程内的发送，不是服务端；用来看客户端自己发了什么）
//   ② 挂 receiveCallback_imp(0x21FEE10) 记录收到的字节长度
//   ③ 挂 OnGameServerMsgReceive(0x16D4180) 记录交付的 msgid
//   → 三者对账：收到的字节数 vs 交付的 msgid 是否能覆盖 29B 的 10008
(function () {
  function apply(exportsObj) {
    exportsObj.arm214 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L214 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L214.push(o); return o;
      };
      var rcvLens = [];
      var delivered = [];
      var c = { rcv: 0, deliv: 0 };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 收到的原始字节数
        try {
          Interceptor.attach(A(0x21FEE10), {
            onEnter: function () {
              c.rcv++;
              var n = -1;
              try { n = this.context.r8.toInt32(); } catch (e) {}
              if (rcvLens.length < 80) rcvLens.push(n);
            }
          });
          L({ k: 'arm', n: 'RCV@0x21FEE10' });
        } catch (e) { L({ k: 'arm-fail', n: 'rcv', e: '' + e }); }

        // 交付给业务的 msgid
        try {
          Interceptor.attach(A(0x16D4180), {
            onEnter: function () {
              c.deliv++;
              var mid = -1;
              try {
                var p = this.context.rcx;
                if (p && !p.isNull()) mid = p.add(0x1c).readS32();
              } catch (e) {}
              if (delivered.length < 80) delivered.push(mid);
            }
          });
          L({ k: 'arm', n: 'DELIV@0x16D4180' });
        } catch (e) { L({ k: 'arm-fail', n: 'deliv', e: '' + e }); }

        out.ok = true;
        out.note = 'armed214(10008 到达对账)';
        out.log = globalThis.__L214;
        globalThis.__STAT214 = function () {
          return { rcvN: c.rcv, lens: rcvLens.slice(0, 80),
                   delivN: c.deliv, ids: delivered.slice(0, 80) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L214;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain214 = function () {
      var a = globalThis.__L214 || [];
      globalThis.__L214 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT214 ? globalThis.__STAT214() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
