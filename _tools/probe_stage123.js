// 阶段123：游戏服连接建立后客户端做了什么 —— 看 OnGameSocketConnect / OnGameServerMsgReceive
//
// 已确立（probe121/122 实测）：
//   tcp=2（NetTcpSocket.ConnectServer 命中 2 次）
//   kcp=0（不走 KCP，游戏服是裸 TCP）
//   dec=6, decOk=6（AESDecrypt 全部成功 —— 包确实被解密了）
//   recv=0（OnGameServerMsgReceive 零命中）
//
// 矛盾点：包能解密却说没被处理。两种解释：
//   A. 解密发生在**登录服**连接上（dec 里含登录服的包），游戏服的包根本没进解密
//   B. 游戏服的接收回调不是 OnGameServerMsgReceive，而是经由 GameSocketContext
//
// 现有相关方法（script.json 权威）：
//   0x16D3560  NetworkUtils.OnGameSocketConnect
//   0x16D4BA0  NetworkUtils.OnGameSocketClose
//   0x16D9050  NetworkUtils.CleanGameSocket
//   0x16D4180  NetworkUtils.OnGameServerMsgReceive   （签名：(ReturnMsg)，静态，rcx=retMsg）
//
// 本探针 3 点，跨函数：
//   CONN   0x16D3560  OnGameSocketConnect      ← 连接建立回调，最关键的判定点
//   MSG    0x16D4180  OnGameServerMsgReceive   （已知零命中，复测）
//   CLOSE  0x16D4BA0  OnGameSocketClose        （是否会立刻关闭）
//
// 判定：
//   CONN 命中 -> 客户端确实认为游戏服连上了，会继续后续流程
//   CONN=0    -> TCP 连上了但 Net 层没回调成功（握手/参数问题）
(function () {
  function apply(exportsObj) {
    exportsObj.arm123 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L123 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L123.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { conn: 0, msg: 0, close: 0 };
      var msgIds = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D3560), {
            onEnter: function (args) {
              c.conn++;
              if (c.conn <= 6) L({ k: 'GS-CONNECT', n: c.conn, tid: tid(),
                a0: args[0].toString(), a1: args[1].toString() });
            }
          });
          L({ k: 'arm', n: 'OnGameSocketConnect@0x16D3560' });
        } catch (e) { L({ k: 'arm-fail', n: 'conn', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D4180), {
            onEnter: function (args) {
              c.msg++;
              var mid = '?';
              try { mid = args[0].readS32(); } catch (e) {}
              if (msgIds.length < 20) msgIds.push(mid);
              if (c.msg <= 8) L({ k: 'GS-MSG', n: c.msg, msgid: mid, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'OnGameServerMsgReceive@0x16D4180' });
        } catch (e) { L({ k: 'arm-fail', n: 'msg', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D4BA0), {
            onEnter: function () { c.close++; if (c.close <= 6) L({ k: 'GS-CLOSE', n: c.close, tid: tid() }); }
          });
          L({ k: 'arm', n: 'OnGameSocketClose@0x16D4BA0' });
        } catch (e) { L({ k: 'arm-fail', n: 'close', e: '' + e }); }

        out.ok = true;
        out.note = 'armed123(游戏服连接回调)';
        out.log = globalThis.__L123;
        globalThis.__STAT123 = function () {
          return { conn: c.conn, msg: c.msg, close: c.close, msgids: msgIds };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L123;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain123 = function () {
      var a = globalThis.__L123 || [];
      globalThis.__L123 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT123 ? globalThis.__STAT123() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
