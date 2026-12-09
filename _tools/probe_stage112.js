// 阶段112：沿用阶段110 已验证的「4 点稀疏」配置，只把函数出口点换成委托调用点
//
// 阶段110（4 点：0xFD20A0 / 0xFD2257 / 0xFD2612 / 0xFD3282）取得可信结果：
//   entry=1, upje=1(al=1), deleg=1, ret=0, exc=0  -> 执行到委托读取，函数不返回
// 阶段111（5 点，多挂了 0x1594DC0 / 0x1595390）直接退化为 hm=0 + 8.5s 退出 ——
//   与阶段105~108 完全相同的症状，证明「hook 点数/位置」本身会破坏客户端。
//   => 后续一律严格控制在 4 点以内，且优先复用已验证通过的组合。
//
// 本探针 = 阶段110 配置 - RET(0xFD3282) + INVOKE(0xFD2646)：
//   HM      0xFD20A0  入口                  （110 已验证可挂）
//   UP-JE   0xFD2257  Unpack 判定           （110 已验证可挂）
//   DELEG   0xFD2612  委托读取              （110 已验证可挂）
//   INVOKE  0xFD2646  委托调用 call 0x2a6ce00 （本次新增，距 DELEG 52 字节，安全）
//
// 判定：
//   INVOKE=0 -> 卡在 0xFD2612~0xFD2646 之间（字段读取/写屏障）
//   INVOKE>0 -> 进入 Func.Invoke，卡点在委托体内或其下
(function () {
  function apply(exportsObj) {
    exportsObj.arm112 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L112 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L112.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { hm: 0, upje: 0, al1: 0, al0: 0, deleg: 0, invoke: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0xFD20A0), {
            onEnter: function () { c.hm++; if (c.hm <= 5) L({ k: 'HM', n: c.hm, tid: tid() }); }
          });
        } catch (e) { L({ k: 'arm-fail', n: 'hm', e: '' + e }); }

        try {
          Interceptor.attach(A(0xFD2257), {
            onEnter: function () {
              c.upje++;
              var al = this.context.rax.toInt32() & 0xff;
              if (al === 0) c.al0++; else c.al1++;
              if (c.upje <= 5) L({ k: 'UP-JE', n: c.upje, al: al });
            }
          });
        } catch (e) { L({ k: 'arm-fail', n: 'upje', e: '' + e }); }

        try {
          Interceptor.attach(A(0xFD2612), {
            onEnter: function () {
              c.deleg++;
              var r14 = this.context.r14;
              var f = null;
              try { f = r14.add(0x148).readPointer(); } catch (e) { f = null; }
              if (c.deleg <= 5) L({ k: 'DELEG', n: c.deleg, r14: r14.toString(),
                f148: (f === null ? 'ERR' : (f.isNull() ? 'NULL' : f.toString())), tid: tid() });
            }
          });
        } catch (e) { L({ k: 'arm-fail', n: 'deleg', e: '' + e }); }

        try {
          Interceptor.attach(A(0xFD2646), {
            onEnter: function () {
              c.invoke++;
              if (c.invoke <= 5) L({ k: 'INVOKE', n: c.invoke, rcx: this.context.rcx.toString(),
                rdx: this.context.rdx.toString(), tid: tid() });
            }
          });
          L({ k: 'arm', n: '委托调用@0xFD2646' });
        } catch (e) { L({ k: 'arm-fail', n: 'invoke', e: '' + e }); }

        out.ok = true;
        out.note = 'armed112(4点/110基线+INVOKE)';
        out.log = globalThis.__L112;
        globalThis.__STAT112 = function () { return c; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L112;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain112 = function () {
      var a = globalThis.__L112 || [];
      globalThis.__L112 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT112 ? globalThis.__STAT112() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
