// 阶段113：三点极远布点 —— 判定「委托体是否执行」与「HandleMessage 是否返回」
//
// 已确立的两条硬事实（均经 3/3 重复验证）：
//   1. probe110（0xFD20A0 / 0xFD2257 / 0xFD2612 / 0xFD3282）稳定：
//      entry=3, upAl1=3(al=1), deleg=3, ret=0, exc=0，客户端跑满 28s 不退出。
//   2. probe112（把 0xFD3282 换成 0xFD2646）稳定退化：
//      hm=0 全零 + 8.3~9.5s 退出。
//   => hook 0xFD2646 这条 call 指令本身会摧毁客户端。阶段105~108 都挂过它，
//      那批「全零 + 7~9s 退出」是探针自伤，不是游戏行为。
//   => 0xFD3282（call 0x289e10 之后 / je 0xfd3282 的汇合点）是安全 hook 点。
//
// 但 probe110 的 ret=0 仍需排除「0xFD3282 hook 根本没生效」这一可能。
// 本探针只挂三个点，两两间距均在万级字节以上，并全部记录 threadId：
//   HM     0xFD20A0  入口            （110 验证）
//   BODY   0x1594DC0 委托体入口       （函数 [0x1594DC0,0x1595827)，不同区域）
//   EXIT   0xFD3282  函数出口/汇合点   （110 验证）
//
// 判定：
//   BODY>0 且 EXIT=0        -> 委托体执行后不回，卡点确定在委托体内或其下游
//   BODY=0 且 EXIT=0        -> 未进入委托体，卡点在 0xFD2612~0xFD2646
//   EXIT>0                  -> 函数能返回，110 的 ret=0 结论需修正
//   HM 与 EXIT 的 tid 不同   -> 区分「业务线程卡住 / 网络线程照常」
(function () {
  function apply(exportsObj) {
    exportsObj.arm113 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L113 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L113.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { hm: 0, body: 0, bodyRet: 0, exit: 0 };
      var hmTid = {}, exitTid = {};

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. 入口
        try {
          Interceptor.attach(A(0xFD20A0), {
            onEnter: function () {
              c.hm++;
              var t = tid();
              hmTid[t] = (hmTid[t] || 0) + 1;
              if (c.hm <= 6) L({ k: 'HM', n: c.hm, tid: t });
            }
          });
          L({ k: 'arm', n: 'HM入口@0xFD20A0' });
        } catch (e) { L({ k: 'arm-fail', n: 'hm', e: '' + e }); }

        // 2. 委托体入口 + 返回
        try {
          Interceptor.attach(A(0x1594DC0), {
            onEnter: function () {
              c.body++;
              if (c.body <= 6) L({ k: 'BODY', n: c.body, tid: tid(), rcx: this.context.rcx.toString() });
            },
            onLeave: function () {
              c.bodyRet++;
              if (c.bodyRet <= 6) L({ k: 'BODY-RET', n: c.bodyRet, ret: this.context.rax.toInt32(), tid: tid() });
            }
          });
          L({ k: 'arm', n: '委托体@0x1594DC0' });
        } catch (e) { L({ k: 'arm-fail', n: 'body', e: '' + e }); }

        // 3. 函数出口
        try {
          Interceptor.attach(A(0xFD3282), {
            onEnter: function () {
              c.exit++;
              var t = tid();
              exitTid[t] = (exitTid[t] || 0) + 1;
              if (c.exit <= 6) L({ k: 'EXIT', n: c.exit, tid: t });
            }
          });
          L({ k: 'arm', n: '函数出口@0xFD3282' });
        } catch (e) { L({ k: 'arm-fail', n: 'exit', e: '' + e }); }

        out.ok = true;
        out.note = 'armed113(三点极远)';
        out.log = globalThis.__L113;
        globalThis.__STAT113 = function () {
          return { hm: c.hm, body: c.body, bodyRet: c.bodyRet, exit: c.exit,
                   hmTid: hmTid, exitTid: exitTid };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L113;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain113 = function () {
      var a = globalThis.__L113 || [];
      globalThis.__L113 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT113 ? globalThis.__STAT113() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
