// 阶段110：稀疏四点定性 —— 专治阶段105~108 的「同函数密集 hook 互相覆写」假象
//
// 阶段108（probe108）在 [0xFD20A0,0xFD32B8) 这一个函数里挂了 8 个点，相邻最近的两点
// 只差 5 字节（0xFD2646 / 0xFD264B）。Frida 的 Interceptor 写入跳转需要覆盖原指令，
// 两点过近必然互相破坏，结果是：整场零命中 + 客户端 8.8s 退出。
// 阶段105/106/107（7~9s 退出）是同一个原因。
//
// 阶段109 改用 4 个分散点后，客户端稳定存活 43s+、每 11.2s 正常重连，并测到
//   HandleMessage 入口命中 / Unpack 返回 al=1 / 零异常。
// 说明此前的「委托卡死」「sExt 委托」结论建立在被 Hook 污染的观测上。
//
// 本探针只挂 4 个点，任意两点间距 > 6 字节，且不碰 0xFD2646~0xFD2A60 区间：
//   HM-ENTRY  0xFD20A0  函数入口
//   UP-JE     0xFD2257  test al,al 后的 je 0xFD3282 —— 执行到此处即读到 Unpack 的 al
//   DELEG     0xFD2612  mov rcx,[r14+0x148]（委托读取，阶段108 声称零命中处）
//   RET       0xFD3282  函数公共出口（正常返回）
//
// 判定表：
//   ENTRY=0                 -> HandleMessage 未被调用（分发链问题）
//   ENTRY>0, UP-JE al=0     -> Unpack 失败，直接返回（协议层问题）
//   ENTRY>0, UP-JE al=1 且 DELEG=0 且 RET>0 -> 中途从内部路径返回
//   ENTRY>0, UP-JE al=1 且 DELEG>0  -> 执行流到委托读取点，关卡在更后面
(function () {
  function apply(exportsObj) {
    exportsObj.arm110 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L110 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L110.push(o); return o;
      };

      var ga = null;
      var c = { entry: 0, upje: 0, upAl0: 0, upAl1: 0, deleg: 0, ret: 0, r14Null: 0, f148Null: 0, exc: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. 入口
        try {
          Interceptor.attach(A(0xFD20A0), {
            onEnter: function (args) {
              c.entry++;
              if (c.entry <= 8) {
                var mid = '?';
                try { mid = args[1].readS32(); } catch (e) {}
                L({ k: 'HM-ENTRY', n: c.entry, msgid: mid });
              }
            }
          });
          L({ k: 'arm', n: 'HM入口@0xFD20A0' });
        } catch (e) { L({ k: 'arm-fail', n: 'entry', e: '' + e }); }

        // 2. Unpack 判定（test al,al 之后的 je；test 不改寄存器，故此处 rax 仍是返回值）
        try {
          Interceptor.attach(A(0xFD2257), {
            onEnter: function () {
              c.upje++;
              var al = this.context.rax.toInt32() & 0xff;
              if (al === 0) c.upAl0++; else c.upAl1++;
              if (c.upje <= 8) L({ k: 'UP-JE', n: c.upje, al: al, rax: this.context.rax.toString() });
            }
          });
          L({ k: 'arm', n: 'Unpack判定@0xFD2257' });
        } catch (e) { L({ k: 'arm-fail', n: 'upje', e: '' + e }); }

        // 3. 委托读取点
        try {
          Interceptor.attach(A(0xFD2612), {
            onEnter: function () {
              c.deleg++;
              var r14 = this.context.r14;
              var f = null;
              if (r14.isNull()) c.r14Null++;
              else { try { f = r14.add(0x148).readPointer(); } catch (e) { f = null; } }
              if (f !== null && f.isNull()) c.f148Null++;
              if (c.deleg <= 8) L({ k: 'DELEG', n: c.deleg,
                r14: r14.toString(), f148: (f === null ? 'ERR' : f.toString()) });
            }
          });
          L({ k: 'arm', n: '委托读取@0xFD2612' });
        } catch (e) { L({ k: 'arm-fail', n: 'deleg', e: '' + e }); }

        // 4. 函数公共出口
        try {
          Interceptor.attach(A(0xFD3282), {
            onEnter: function () { c.ret++; if (c.ret <= 8) L({ k: 'RET', n: c.ret }); }
          });
          L({ k: 'arm', n: '函数出口@0xFD3282' });
        } catch (e) { L({ k: 'arm-fail', n: 'ret', e: '' + e }); }

        out.ok = true;
        out.note = 'armed110(稀疏四点)';
        out.log = globalThis.__L110;
        globalThis.__STAT110 = function () { return c; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L110;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain110 = function () {
      var a = globalThis.__L110 || [];
      globalThis.__L110 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT110 ? globalThis.__STAT110() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
