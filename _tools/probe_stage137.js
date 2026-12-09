// 阶段137：socket 层实写验证 —— 三道闸全开后字节到底有没有出网卡
//
// 已确立（probe129/131/136 + 静态交叉验证）：
//   闸一 interval=3000秒（probe128 xmm0=2.87 vs 3000）
//   闸二 缓存去重 23/24 命中（probe131）
//   闸三 m_bNetConnectSuccess 恒为 0，1637/1637 次判定全为 0（probe136 flag0=1637 flag1=0）
//   三闸全开（WOR_PROBE129 + WOR_PROBE136 强制跳过）后，服务端 4106 仍 0 字节，
//   且连接变成 6 秒周期重连（= MSG_SEND_TIMEOUT = RECONNECT_TIMEOUT）
//
// 关键问题：客户端是「写到了另一个 socket」还是「根本没写」。
//
// NetTcpSocket 发送方法（script.json 权威）：
//   0x2201EF0  SendData
//   0x22025D0  SendRawDataAync
//   0x22027B0  SendRawData        ★ 最底层裸数据写
//   0x2200830  SendCallback
//
// 本探针挂 2 点（不同函数，跨度大）：
//   RAW    0x22027B0  SendRawData（进入/返回都记，带长度）
//   SDATA  0x2201EF0  SendData
//
// 判定：
//   RAW>0 且服务端仍 0 字节 -> 写到了别的连接（socket 实例不对）
//   RAW=0                  -> 数据仍在客户端内部，未到 socket 层
(function () {
  function apply(exportsObj) {
    exportsObj.arm137 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L137 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L137.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { rawIn: 0, rawOut: 0, sdIn: 0, sdOut: 0 };
      var lens = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x22027B0), {
            onEnter: function (args) {
              c.rawIn++;
              var o = { k: 'RAW-IN', n: c.rawIn, tid: tid(),
                this_sock: args[0].toString() };
              // 第二个参数通常是 byte[]，第三个是长度/偏移；尽量读一个长度
              try { o.a1 = args[1].toInt32(); } catch (e) {}
              try { o.a2 = args[2].toInt32(); } catch (e) {}
              if (c.rawIn <= 10) L(o);
            },
            onLeave: function () {
              c.rawOut++;
              var v = this.context.rax.toInt32();
              if (lens.length < 20) lens.push(v);
              if (c.rawOut <= 10) L({ k: 'RAW-RET', n: c.rawOut, ret: v, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'NetTcpSocket.SendRawData@0x22027B0' });
        } catch (e) { L({ k: 'arm-fail', n: 'raw', e: '' + e }); }

        try {
          Interceptor.attach(A(0x2201EF0), {
            onEnter: function () {
              c.sdIn++;
              if (c.sdIn <= 8) L({ k: 'SD-IN', n: c.sdIn, tid: tid(),
                this_sock: this.context.rcx.toString() });
            },
            onLeave: function () {
              c.sdOut++;
              if (c.sdOut <= 8) L({ k: 'SD-RET', n: c.sdOut,
                ret: this.context.rax.toInt32() });
            }
          });
          L({ k: 'arm', n: 'NetTcpSocket.SendData@0x2201EF0' });
        } catch (e) { L({ k: 'arm-fail', n: 'sd', e: '' + e }); }

        out.ok = true;
        out.note = 'armed137(socket实写)';
        out.log = globalThis.__L137;
        globalThis.__STAT137 = function () {
          return { rawIn: c.rawIn, rawOut: c.rawOut, sdIn: c.sdIn, sdOut: c.sdOut,
                   retSamples: lens.slice(0, 20) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L137;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain137 = function () {
      var a = globalThis.__L137 || [];
      globalThis.__L137 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT137 ? globalThis.__STAT137() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
