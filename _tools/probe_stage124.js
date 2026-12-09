// 阶段124：游戏服收发总闸 —— SendData / SendExchangeSessionKey / OnGameServerMsgReceive
//
// 已确立（probe121~123 实测）：
//   NetTcpSocket.ConnectServer 命中 2 次（走 TCP，不走 KCP）
//   OnGameSocketConnect(bSuccess=true) 命中（4.049s，客户端认为连上了）
//   AESDecrypt 成功 6/6
//   OnGameServerMsgReceive = 0（服务端发的包一次都没进消息回调）
//   OnGameSocketClose 命中 1 次（约 23.9s，20s 超时后断开重连）
//
// 关键方法（script.json 权威，全在 NetworkUtils 里）：
//   0x16D6E80  SendExchangeSessionKey   <- 连上后应主动发这个
//   0x16D78A0  SendData                 <- 统一发包入口
//   0x16D31B0  ConnectGameServer        <- 游戏服连接发起
//   0x16D7020  ReconnectGameServerByProxyIP
//
// 判定目标：客户端连上后到底有没有尝试发 Exchange_SessionKey_CS。
//   若 SendData=0 -> 客户端根本没进入发包阶段，卡在连接成功的后续判断里
//   若 SendData>0 但服务端没收到 -> 发包被丢弃（缓存窗口 CheckSendMsgWindow）
//
// 挂 3 点，全部不同函数：
//   SD    0x16D78A0  SendData
//   ESK   0x16D6E80  SendExchangeSessionKey
//   CGS   0x16D31B0  ConnectGameServer
(function () {
  function apply(exportsObj) {
    exportsObj.arm124 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L124 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L124.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { sd: 0, esk: 0, cgs: 0 };
      var sdLens = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D78A0), {
            onEnter: function (args) {
              c.sd++;
              if (c.sd <= 10) L({ k: 'SEND-DATA', n: c.sd, tid: tid(),
                a0: args[0].toString(), a1: args[1].toString() });
            },
            onLeave: function () {
              if (c.sd <= 10) L({ k: 'SEND-DATA-RET', n: c.sd, rax: this.context.rax.toString() });
            }
          });
          L({ k: 'arm', n: 'SendData@0x16D78A0' });
        } catch (e) { L({ k: 'arm-fail', n: 'sd', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D6E80), {
            onEnter: function () { c.esk++; if (c.esk <= 6) L({ k: 'EXCH-KEY', n: c.esk, tid: tid() }); }
          });
          L({ k: 'arm', n: 'SendExchangeSessionKey@0x16D6E80' });
        } catch (e) { L({ k: 'arm-fail', n: 'esk', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D31B0), {
            onEnter: function (args) {
              c.cgs++;
              if (c.cgs <= 6) L({ k: 'CONNECT-GS', n: c.cgs, tid: tid(),
                a0: args[0].toString() });
            }
          });
          L({ k: 'arm', n: 'ConnectGameServer@0x16D31B0' });
        } catch (e) { L({ k: 'arm-fail', n: 'cgs', e: '' + e }); }

        out.ok = true;
        out.note = 'armed124(游戏服收发总闸)';
        out.log = globalThis.__L124;
        globalThis.__STAT124 = function () {
          return { sd: c.sd, esk: c.esk, cgs: c.cgs };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L124;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain124 = function () {
      var a = globalThis.__L124 || [];
      globalThis.__L124 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT124 ? globalThis.__STAT124() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
