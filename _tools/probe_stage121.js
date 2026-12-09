// 阶段121：游戏服连接后客户端是否在收发 —— 直接看 socket 层
//
// 已确立（probe120 实测）：
//   init=1, idx=1（IndexOf 找到冒号）, conn=1（0xFD1D1A 分支执行）
//   日志实证 [4106] CONN from 127.0.0.1 —— 客户端确实连上了游戏服
//   但连上后一字节不发，约 20s 断开重连
//
// 现有事实补充（静态）：
//   0x2ED5950 = XList<StringWrapper>.GetEnumerator
//   0x27BF10  = List<StringWrapper> 枚举器的 MoveNext（inc [rbx]）
//   0x253E4B0 = System.Convert.ToInt32（端口串转 int）
//   => InitGameServer 在 0xFD1B32 附近只是**解析 vConnServer 地址列表**，
//      真正的连接动作在解析之后。
//
// 本探针只回答：连上 4106 之后，客户端有没有在网络层动过。
// 挂 3 点：
//   SR     0x16D4180  OnGameServerMsgReceive（服务端发来的包是否被处理）
//   TCPC   0x21FB8D0  NetTcpSocket.ConnectServer（是否走 TCP 连接路径）
//   KCPC   0xD44AD0   NetKcpSocket.ConnectServer（是否走 KCP 连接路径）
// 两点 0x21FB8D0 / 0xD44AD0 距离极远，与 0x16D4180 也不冲突。
(function () {
  function apply(exportsObj) {
    exportsObj.arm121 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L121 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L121.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { recv: 0, tcp: 0, kcp: 0 };
      var recvMsgIds = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D4180), {
            onEnter: function (args) {
              c.recv++;
              var mid = '?';
              try { mid = args[0].readS32(); } catch (e) {}
              if (recvMsgIds.length < 20) recvMsgIds.push(mid);
              if (c.recv <= 8) L({ k: 'GS-RECV', n: c.recv, msgid: mid,
                ptr: args[0].toString(), tid: tid() });
            }
          });
          L({ k: 'arm', n: 'OnGameServerMsgReceive@0x16D4180' });
        } catch (e) { L({ k: 'arm-fail', n: 'recv', e: '' + e }); }

        try {
          Interceptor.attach(A(0x21FB8D0), {
            onEnter: function () { c.tcp++; if (c.tcp <= 5) L({ k: 'TCP-CONN', n: c.tcp, tid: tid() }); }
          });
          L({ k: 'arm', n: 'NetTcpSocket.ConnectServer@0x21FB8D0' });
        } catch (e) { L({ k: 'arm-fail', n: 'tcp', e: '' + e }); }

        try {
          Interceptor.attach(A(0xD44AD0), {
            onEnter: function () { c.kcp++; if (c.kcp <= 5) L({ k: 'KCP-CONN', n: c.kcp, tid: tid() }); }
          });
          L({ k: 'arm', n: 'NetKcpSocket.ConnectServer@0xD44AD0' });
        } catch (e) { L({ k: 'arm-fail', n: 'kcp', e: '' + e }); }

        out.ok = true;
        out.note = 'armed121(游戏服收发)';
        out.log = globalThis.__L121;
        globalThis.__STAT121 = function () {
          return { recv: c.recv, tcp: c.tcp, kcp: c.kcp, msgids: recvMsgIds };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L121;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain121 = function () {
      var a = globalThis.__L121 || [];
      globalThis.__L121 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT121 ? globalThis.__STAT121() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
