// 阶段109：HandleMessage 前段入口/Unpack 定性 —— 只挂函数前部 4 个点，不碰 0xFD26xx
//
// 阶段108（probe108）观测结果：0xFD2646/0xFD264B/0xFD2681/0xFD2832/0xFD2A60/0xFD32B2
// 全部零命中，且 STAT 整场为 0。说明执行流在 0xFD2609（test r14,r14）之前就已经离开函数。
//
// 静态反汇编（dis_pe.py + pe_funcs.py，.pdata 权威边界）：
//   函数 [0xFD20A0, 0xFD32B8) = HandleMessage，4632 字节
//   0xFD211C  call 0x5efa00      ; 静态初始化屏障
//   0xFD2250  call 0x1aab640     ; ★ Unpack，返回点 0xFD2255
//   0xFD2609  test r14,r14       ; ★ 阶段108 之前最后的判定点
//   0xFD32B2  call 0x62f7d0      ; 异常抛桩
//
// 本探针只观测 0xFD20A0 / 0xFD2250 / 0xFD2255 / 0xFD32B2，全部落在函数前 0x460 字节内，
// 刻意避开阶段105/106/107/108 都挂过的 0xFD26xx~0xFD2Axx 区间（那批实验客户端稳定 7~9s 退出）。
// 目的：拿到 Unpack 的 al 与入口命中数，判定「提前返回」发生在哪一步。
(function () {
  function apply(exportsObj) {
    exportsObj.arm109 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L109 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L109.push(o); return o;
      };

      var ga = null;
      var c = { entry: 0, unpackIn: 0, unpackRet: 0, al0: 0, al1: 0, exc: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. HandleMessage 入口
        try {
          Interceptor.attach(A(0xFD20A0), {
            onEnter: function (args) {
              c.entry++;
              if (c.entry <= 6) L({ k: 'HM-ENTRY', n: c.entry,
                rcx: args[0].toString(), rdx: args[1].toString(),
                msgid: (function () { try { return args[1].readS32(); } catch (e) { return '?'; } })() });
            }
          });
          L({ k: 'arm', n: 'HandleMessage入口@0xFD20A0', rva: '0xfd20a0' });
        } catch (e) { L({ k: 'arm-fail', n: 'entry', e: '' + e }); }

        // 2. Unpack 调用前（记录 this 与参数）
        try {
          Interceptor.attach(A(0xFD2250), {
            onEnter: function () {
              c.unpackIn++;
              if (c.unpackIn <= 6) L({ k: 'UNPACK-IN', n: c.unpackIn,
                rcx: this.context.rcx.toString(), rdx: this.context.rdx.toString() });
            }
          });
        } catch (e) { L({ k: 'arm-fail', n: 'unpackin', e: '' + e }); }

        // 3. Unpack 返回点 —— 读 al（1=成功 0=失败）
        try {
          Interceptor.attach(A(0xFD2255), {
            onEnter: function () {
              c.unpackRet++;
              var al = this.context.rax.toInt32() & 0xff;
              if (al === 0) c.al0++; else c.al1++;
              if (c.unpackRet <= 8) L({ k: 'UNPACK-RET', n: c.unpackRet, al: al });
            }
          });
          L({ k: 'arm', n: 'Unpack返回@0xFD2255', rva: '0xfd2255' });
        } catch (e) { L({ k: 'arm-fail', n: 'unpackret', e: '' + e }); }

        // 4. 异常抛桩（阶段108 已证明可安全挂载）
        try {
          Interceptor.attach(A(0xFD32B2), {
            onEnter: function () {
              c.exc++;
              if (c.exc <= 4) {
                var r = [];
                try {
                  var f = Thread.backtrace(this.context, Backtracer.FUZZY).slice(0, 14);
                  for (var i = 0; i < f.length; i++) {
                    var m = Process.findModuleByAddress(f[i]);
                    r.push(m ? (m.name + '+0x' + f[i].sub(m.base).toInt32().toString(16)) : ('' + f[i]));
                  }
                } catch (e) { r.push('bt-err'); }
                L({ k: 'NULL-EXIT', n: c.exc, bt: r });
              }
            }
          });
          L({ k: 'arm', n: 'null出口@0xFD32B2', rva: '0xfd32b2' });
        } catch (e) { L({ k: 'arm-fail', n: 'nullexit', e: '' + e }); }

        out.ok = true;
        out.note = 'armed109(前段定性)';
        out.log = globalThis.__L109;
        globalThis.__STAT109 = function () { return c; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L109;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain109 = function () {
      var a = globalThis.__L109 || [];
      globalThis.__L109 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT109 ? globalThis.__STAT109() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
