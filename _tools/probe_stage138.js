// 阶段138：游戏服接收路径 vs 登录服 —— 为什么 Connect_SC 解密成功却不被处理
//
// 已确立（probe122 实测）：
//   AESDecrypt 成功 6/6（dec=6, decOk=6）—— 包确实被解密
//   OnGameServerMsgReceive(0x16D4180) 零命中（recv=0）—— 没进游戏服消息回调
//
// 对话服/游戏服接收路径（script.json 权威）：
//   0xFCC330  LoginReceiveMessage.LoginSocketOnRecv   （登录服，已多次命中）
//   0x16D4180 NetworkUtils.OnGameServerMsgReceive     （游戏服，零命中）
//   0x21FEE10  receiveCallback_imp                    （底层收包，阶段85 用过）
//   0x16D3560 NetworkUtils.OnGameSocketConnect
//
// 【重要的可能性】客户端可能把游戏服连接也接到 LoginSocketOnRecv，
// 由内部按 msgid 分发；也可能游戏服 socket 有自己的接收回调。
//
// 本探针 3 点：
//   LSRECV  0xFCC330  LoginSocketOnRecv（登录+游戏都命中则说明共用路径）
//   GSSRV   0x16D4180 OnGameServerMsgReceive
//   RAWRCV  0x21FEE10 receiveCallback_imp（底层收包总数）
//
// 判定：
//   RAWRCV 在 4106 连接后仍有增长，但 LSRECV/GSSRV 都不动
//     -> 包被读进来但分发入口不同，需找第三个入口
//   LSRECV 命中 -> 游戏服与登录服共用接收路径，问题在分发内部分支
(function () {
  function apply(exportsObj) {
    exportsObj.arm138 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L138 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L138.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { lsrecv: 0, gssrv: 0, rawrcv: 0 };
      var lsMsgs = [];

      function rdMsgid(p) {
        try {
          if (!p || p.isNull()) return 'NULL';
          return p.readS32();
        } catch (e) { return 'ERR'; }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0xFCC330), {
            onEnter: function (args) {
              c.lsrecv++;
              var mid = rdMsgid(args[1]);
              if (lsMsgs.length < 30) lsMsgs.push(mid);
              if (c.lsrecv <= 10) L({ k: 'LS-RECV', n: c.lsrecv, msgid: mid, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'LoginSocketOnRecv@0xFCC330' });
        } catch (e) { L({ k: 'arm-fail', n: 'lsrecv', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D4180), {
            onEnter: function () {
              c.gssrv++;
              if (c.gssrv <= 8) L({ k: 'GS-SRV', n: c.gssrv, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'OnGameServerMsgReceive@0x16D4180' });
        } catch (e) { L({ k: 'arm-fail', n: 'gssrv', e: '' + e }); }

        try {
          Interceptor.attach(A(0x21FEE10), {
            onEnter: function () {
              c.rawrcv++;
              if (c.rawrcv <= 10) {
                var o = { k: 'RAW-RECV', n: c.rawrcv, tid: tid() };
                try { o.nRetLen = this.context.rdx.toInt32(); } catch (e) {}
                L(o);
              }
            }
          });
          L({ k: 'arm', n: 'receiveCallback_imp@0x21FEE10' });
        } catch (e) { L({ k: 'arm-fail', n: 'rawrcv', e: '' + e }); }

        out.ok = true;
        out.note = 'armed138(接收路径对比)';
        out.log = globalThis.__L138;
        globalThis.__STAT138 = function () {
          return { lsrecv: c.lsrecv, gssrv: c.gssrv, rawrcv: c.rawrcv,
                   lsMsgs: lsMsgs.slice(0, 30) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L138;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain138 = function () {
      var a = globalThis.__L138 || [];
      globalThis.__L138 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT138 ? globalThis.__STAT138() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
