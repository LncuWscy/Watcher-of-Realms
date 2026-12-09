// 阶段122：游戏服握手包为何不被处理 —— 看 AESDecrypt 有没有被调用
//
// 已确立（probe121 实测）：
//   tcp=2（走了 TCP 连接路径，两次）
//   kcp=0（不走 KCP）
//   recv=0（OnGameServerMsgReceive 一次都没被调用）
//   => 我发的 Net_Connect_SC 握手包（27B 明文 / 加密后 ~40B 帧）客户端没处理。
//
// 两种可能：
//   A. 包到了但解密失败/帧切分失败 -> 解密入口会被调用，但结果无效
//   B. 包根本没被读      -> 解密入口零命中
//
// 挂 2 点 + 1 个对照：
//   TCP-CONN  0x21FB8D0  NetTcpSocket.ConnectServer    （已知命中 2 次，作对照）
//   DEC       0x16D26F0  NetworkUtils.AESDecrypt       （游戏服/登录服统一解密入口）
// 两点距离极远（不同函数、不同区域），安全。
// 同时记录 AESDecrypt 的输入输出长度，判断解密是否成立。
(function () {
  function apply(exportsObj) {
    exportsObj.arm122 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L122 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L122.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { tcp: 0, dec: 0, decOk: 0, enc: 0 };
      var decLens = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x21FB8D0), {
            onEnter: function () { c.tcp++; if (c.tcp <= 5) L({ k: 'TCP-CONN', n: c.tcp, tid: tid() }); }
          });
          L({ k: 'arm', n: 'TCP-CONN@0x21FB8D0' });
        } catch (e) { L({ k: 'arm-fail', n: 'tcp', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D26F0), {
            onEnter: function () {
              c.dec++;
              if (c.dec <= 10) L({ k: 'DEC', n: c.dec, tid: tid(),
                rcx: this.context.rcx.toString(), rdx: this.context.rdx.toString() });
            },
            onLeave: function () {
              var v = this.context.rax;
              if (decLens.length < 20) decLens.push(v.isNull() ? -1 : 1);
              if (!v.isNull()) c.decOk++;
              if (c.dec <= 10) L({ k: 'DEC-RET', n: c.dec, rax: v.toString() });
            }
          });
          L({ k: 'arm', n: 'AESDecrypt@0x16D26F0' });
        } catch (e) { L({ k: 'arm-fail', n: 'dec', e: '' + e }); }

        out.ok = true;
        out.note = 'armed122(解密入口)';
        out.log = globalThis.__L122;
        globalThis.__STAT122 = function () {
          return { tcp: c.tcp, dec: c.dec, decOk: c.decOk };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L122;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain122 = function () {
      var a = globalThis.__L122 || [];
      globalThis.__L122 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT122 ? globalThis.__STAT122() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
