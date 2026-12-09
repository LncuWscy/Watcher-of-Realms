// 阶段120：InitGameServer 是否被调用 + 游戏服连接是否真正建立
//
// 已确立（全部多次重复验证）：
//   probe113 用合法 sExt 结构后：hm=1, body=1, bodyRet=1, exit=1（卡点已通）
//   日志实证：CheckUpgrade_SC 明文 56B -> 81B（sExt 26B 嵌套结构）
//             [4106] CONN from 127.0.0.1  ← 客户端真的连上了游戏服
//
// 但连上 4106 后客户端一字节不发，静置 20s 断开重连。
// 本探针只回答一个问题：InitGameServer 到底有没有被调用、走到哪一步。
//
// 反汇编（0xFD16E0，函数 [0xFD16E0,0xFD2097) 2487B）关键分支：
//   0xFD17E5  call 0x289c10   IndexOf(vConnServer[i], ":")
//   0xFD17EC  jle 0xFD1A8D    没有冒号 -> 走 fallback/失败
//   0xFD1B32  call 0x2ED5950  （连接建立/配置）
//   0xFD1DBF  call 0x2ED5950  （第二条连接路径）
//   0xFD2023  call 0x62f7d0   异常抛桩
//
// 挂点（3 点，跨度大、互不干扰）：
//   INIT    0xFD16E0  InitGameServer 入口
//   IDX     0xFD17EA  IndexOf 返回后（读 eax 判断冒号是否存在）
//   CONN    0xFD1B32  第一条连接路径
(function () {
  function apply(exportsObj) {
    exportsObj.arm120 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L120 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L120.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { init: 0, idx: 0, conn: 0, exc: 0, idx2: 0, conn2: 0 };
      var idxVals = [];
      var idx2Vals = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0xFD16E0), {
            onEnter: function (args) {
              c.init++;
              if (c.init <= 6) L({ k: 'INIT', n: c.init, tid: tid(),
                rdx: args[1].toString() });
            }
          });
          L({ k: 'arm', n: 'InitGameServer@0xFD16E0' });
        } catch (e) { L({ k: 'arm-fail', n: 'init', e: '' + e }); }

        try {
          Interceptor.attach(A(0xFD17EA), {
            onEnter: function () {
              c.idx++;
              var v = this.context.rax.toInt32();
              if (idxVals.length < 12) idxVals.push(v);
              if (c.idx <= 6) L({ k: 'IDX', n: c.idx, eax: v,
                colonFound: (v > 0) });
            }
          });
          L({ k: 'arm', n: 'IndexOf返回@0xFD17EA' });
        } catch (e) { L({ k: 'arm-fail', n: 'idx', e: '' + e }); }

        // 一条连接路径的汇合点（与 0xFD1B1C 相距 0x1FE，安全）
        try {
          Interceptor.attach(A(0xFD1D1A), {
            onEnter: function () { c.conn++; if (c.conn <= 4) L({ k: 'CONN', n: c.conn, tid: tid() }); }
          });
          L({ k: 'arm', n: '连接分支@0xFD1D1A' });
        } catch (e) { L({ k: 'arm-fail', n: 'conn', e: '' + e }); }

        // 第二处 IndexOf（0xFD1B15 call 0x289c10）返回点：jle 0xFD1D1A 决定走哪条连接路径
        try {
          Interceptor.attach(A(0xFD1B1C), {
            onEnter: function () {
              c.idx2++;
              var v = this.context.rax.toInt32();
              if (idx2Vals.length < 12) idx2Vals.push(v);
              if (c.idx2 <= 6) L({ k: 'IDX2', n: c.idx2, eax: v });
            }
          });
          L({ k: 'arm', n: '第二IndexOf@0xFD1B1C' });
        } catch (e) { L({ k: 'arm-fail', n: 'idx2', e: '' + e }); }

        // 另一条连接路径
        try {
          Interceptor.attach(A(0xFD1DBF), {
            onEnter: function () { c.conn2++; if (c.conn2 <= 4) L({ k: 'CONN2', n: c.conn2, tid: tid() }); }
          });
          L({ k: 'arm', n: '连接路径2@0xFD1DBF' });
        } catch (e) { L({ k: 'arm-fail', n: 'conn2', e: '' + e }); }

        out.ok = true;
        out.note = 'armed120(InitGameServer链路)';
        out.log = globalThis.__L120;
        globalThis.__STAT120 = function () {
          return { init: c.init, idx: c.idx, idx2: c.idx2, conn: c.conn, conn2: c.conn2,
                   idxVals: idxVals, idx2Vals: idx2Vals };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L120;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain120 = function () {
      var a = globalThis.__L120 || [];
      globalThis.__L120 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT120 ? globalThis.__STAT120() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
