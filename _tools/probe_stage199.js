// 阶段199：InitGameServer 的各前置条件实测
//
// probe198 结果：seg=0 / addIP=0 / addPort=0
//  => 0xFD1DA5 之后的 vBattleProxy 处理段完全没执行。
//
// 需要逐个确认前置条件。按静态顺序：
//   0xFD1AA1  cmp dword[r12+0x58], 0 / jbe 0xFD1D1A   iRetryNum
//   0xFD1AAD  mov rbx,[rdi+0xd0]                       m_lGameServerProxyIP
//   0xFD1AB4  test rbx,rbx / je 0xFD2023
//   0xFD1ABD  mov r8d,[rbx+0x18]                       已有条数
//   0xFD1AC4  jle 0xFD1AD8
//   0xFD1D1A  ...（jbe 落点）
//   0xFD1DA5  test eax,eax / jle 0xFD1FD7              ★ vBattleProxy.Count
//
// 本探针在 3 个关键判定点读实参，直接看哪个为 0。
(function () {
  function apply(exportsObj) {
    exportsObj.arm199 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L199 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L199.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var c = { a: 0, b: 0, d: 0, e: 0 };

      function i32(p, off) {
        try { if (p && !p.isNull()) return p.add(off).readS32(); } catch (e) {}
        return -999999;
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① iRetryNum 判定
        try {
          Interceptor.attach(A(0xFD1AA1), {
            onEnter: function () {
              c.a++;
              var v = -1;
              try { v = this.context.r12.add(0x58).readS32(); } catch (e) {}
              if (c.a <= 6) L({ k: 'C1-iRetryNum', n: c.a, val: v, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'C1@0xFD1AA1' });
        } catch (e) { L({ k: 'arm-fail', n: 'c1', e: '' + e }); }

        // ② m_lGameServerProxyIP 已有条数
        try {
          Interceptor.attach(A(0xFD1ABD), {
            onEnter: function () {
              c.b++;
              var lst = null, len = -1;
              try { lst = this.context.rbx; len = i32(lst, 0x18); } catch (e) {}
              if (c.b <= 6) L({ k: 'C2-proxyIPCount', n: c.b, len: len, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'C2@0xFD1ABD' });
        } catch (e) { L({ k: 'arm-fail', n: 'c2', e: '' + e }); }

        // ③ vBattleProxy.Count 判定（最关键）
        try {
          Interceptor.attach(A(0xFD1DA5), {
            onEnter: function () {
              c.d++;
              var v = -1;
              try { v = this.context.rax.toInt32(); } catch (e) {}
              if (c.d <= 8) L({ k: 'C4-vBattleProxyCount', n: c.d, val: v, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'C4@0xFD1DA5' });
        } catch (e) { L({ k: 'arm-fail', n: 'c4', e: '' + e }); }

        // ④ InitGameServer 入口（确认整函数是否被调）
        try {
          Interceptor.attach(A(0xFD16E0), {
            onEnter: function () {
              c.e++;
              if (c.e <= 4) L({ k: 'INIT-ENTRY', n: c.e, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'ENTRY@0xFD16E0' });
        } catch (e) { L({ k: 'arm-fail', n: 'e', e: '' + e }); }

        out.ok = true;
        out.note = 'armed199(InitGameServer 前置条件)';
        out.log = globalThis.__L199;
        globalThis.__STAT199 = function () {
          return { initEntry: c.e, c1: c.a, c2: c.b, c4: c.d };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L199;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain199 = function () {
      var a = globalThis.__L199 || [];
      globalThis.__L199 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT199 ? globalThis.__STAT199() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
