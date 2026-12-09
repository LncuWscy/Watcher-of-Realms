// 阶段111：卡点二分 —— 定位「HandleMessage 不返回」究竟停在委托链路哪一环
//
// 阶段110 铁证（稀疏四点，无 Hook 覆写）：
//   entry=1, upje=1(al=1), deleg=1, ret=0, exc=0
//   => 执行流确实到达 0xFD2612（委托读取），Unpack 成功、无异常，但函数**从不返回**。
//   阶段105~108 的「全零 + 7~9s 退出」由此判定为 Frida 同函数密集 Hook 覆写造成，
//   阶段55~57「委托内部 CDN 循环卡死」的结论建立在被污染的观测上，需要重测。
//
// 反汇编（dis_pe.py + pe_funcs.py .pdata）：
//   0xFD2612  mov rcx,[r14+0x148]              ; 委托对象
//   0xFD2646  call 0x2a6ce00                   ; Func<StringWrapper,int>.Invoke
//   0x2A6CE00 函数 [0x2A6CE00,0x2A6D0C5) 709B   ; IL2CPP 生成的 Invoke 桩
//   0x1594DC0 函数 [0x1594DC0,0x1595827) 2663B  ; <PackLoginCheckUpgradeExt>b__33_0 委托体
//   0x1595390 上述函数 +0x5D0                    ; 阶段55 声称的「CDN 循环入口」
//
// 本探针 5 点，任意两点间距 > 40 字节，逐层二分：
//   HM     0xFD20A0  入口（对照）
//   DELEG  0xFD2612  委托读取（对照）
//   INVOKE 0xFD2646  委托调用点       -> 命中则说明卡在 Invoke 之内
//   BODY   0x1594DC0 委托体入口       -> 命中则说明卡在委托体内部
//   LOOP   0x1595390 委托体循环入口   -> 高频命中即为死循环
// 同时记录线程 ID，区分「业务线程卡住」与「网络线程照常重连」。
(function () {
  function apply(exportsObj) {
    exportsObj.arm111 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L111 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L111.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { hm: 0, deleg: 0, invoke: 0, body: 0, loop: 0, loopFirst: 0, bodyRet: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0xFD20A0), {
            onEnter: function () { c.hm++; if (c.hm <= 6) L({ k: 'HM', n: c.hm, tid: tid() }); }
          });
        } catch (e) { L({ k: 'arm-fail', n: 'hm', e: '' + e }); }

        try {
          Interceptor.attach(A(0xFD2612), {
            onEnter: function () { c.deleg++; if (c.deleg <= 6) L({ k: 'DELEG', n: c.deleg, tid: tid() }); }
          });
        } catch (e) { L({ k: 'arm-fail', n: 'deleg', e: '' + e }); }

        try {
          Interceptor.attach(A(0xFD2646), {
            onEnter: function () { c.invoke++; if (c.invoke <= 6) L({ k: 'INVOKE', n: c.invoke, tid: tid() }); }
          });
          L({ k: 'arm', n: '委托调用@0xFD2646' });
        } catch (e) { L({ k: 'arm-fail', n: 'invoke', e: '' + e }); }

        try {
          Interceptor.attach(A(0x1594DC0), {
            onEnter: function () {
              c.body++;
              if (c.body <= 6) L({ k: 'BODY', n: c.body, tid: tid(), rcx: this.context.rcx.toString() });
            },
            onLeave: function () {
              c.bodyRet++;
              if (c.bodyRet <= 6) L({ k: 'BODY-RET', n: c.bodyRet, ret: this.context.rax.toInt32() });
            }
          });
          L({ k: 'arm', n: '委托体入口@0x1594DC0(+onLeave)' });
        } catch (e) { L({ k: 'arm-fail', n: 'body', e: '' + e }); }

        try {
          Interceptor.attach(A(0x1595390), {
            onEnter: function () {
              c.loop++;
              var now = Date.now() - T0;
              if (c.loopFirst === 0) c.loopFirst = now;
              // 限流：只在次数很少或每 500 次时记一条，避免死循环把内存打爆
              if (c.loop <= 6 || (c.loop % 500) === 0) {
                L({ k: 'LOOP', n: c.loop, tid: tid(), ebx: this.context.rbx.toInt32() });
              }
            }
          });
          L({ k: 'arm', n: '委托体循环@0x1595390' });
        } catch (e) { L({ k: 'arm-fail', n: 'loop', e: '' + e }); }

        out.ok = true;
        out.note = 'armed111(委托链路五分)';
        out.log = globalThis.__L111;
        globalThis.__STAT111 = function () { return c; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L111;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain111 = function () {
      var a = globalThis.__L111 || [];
      globalThis.__L111 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT111 ? globalThis.__STAT111() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
