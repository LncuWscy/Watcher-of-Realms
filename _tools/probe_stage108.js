// 阶段108：HandleMessage(CheckUpgrade_SC) 出口定性 —— 一次运行判定「卡死 / 抛异常 / 走更新分支」
//
// 静态反汇编（dis_pe.py，本地 PE 静态解读，未启动游戏）确定的事实：
//
//   0xFD25E0+  HandleMessage 主体
//   0xFD262E  movups xmm0,[rax+0x110]      ; rax=[rbp+0xb8]=CheckUpgrade_SC，+0x110 = sExt
//   0xFD2646  call 0x2a6ce00               ; Func<StringWrapper,int>.Invoke(rcx=委托, rdx=&sExt, r8=methodInfo)
//   0xFD264B  mov [rbp+0xa8],r12           ; 委托返回后
//   0xFD2659  mov [rbp+0xa8],eax           ; ★ 委托返回值 eax
//   0xFD2672  cmp eax,-9                   ; 委托返回 -9 是特殊码
//   0xFD2681  jne 0xfd2ab6                 ; 走 -9 分支
//   0xFD2687  test rax,rax / je 0xfd32b2   ; [rbp+0xb8] 为 null -> 抛异常
//   0xFD282D  call 0xfd1320                ; CheckForceUpdate
//   0xFD2832  test al,al
//   0xFD2834  jne 0xfd2ca2                 ; ★ al!=0 -> 更新分支(调用 0xfd15b0)
//   0xFD283A+ al==0 -> 继续，最终 0xFD2A60 call 0xfd16e0 (InitGameServer)
//   0xFD32B2  call 0x62f7d0 + int3         ; ★ IL2CPP 异常抛出桩（null 检查失败出口）
//
// 阶段55~57 把「客户端静止」解释为委托死循环，但一直没有出口证据。
// 本探针只观测，不修改任何寄存器/内存，用出口命中情况区分三种可能：
//   A. 委托不返回      -> INVOKE 命中、RET 零命中
//   B. 抛异常被上层吞  -> 0xFD32B2 / 0x62F7D0 命中（附异常栈）
//   C. 走更新分支      -> CFU-RET al!=0 且 UPD-BRANCH 命中
//   D. 正常进游戏服    -> INIT 命中
(function () {
  function apply(exportsObj) {
    exportsObj.arm108 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L108 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0;
        o.s = (++seq);
        globalThis.__L108.push(o);
        return o;
      };

      var ga = null;
      var c = { deleg: 0, invoke: 0, ret: 0, m9: 0, nullExit: 0, cfu: 0, up: 0, init: 0, exc: 0 };

      function bt(ctx, n) {
        var r = [];
        try {
          var f = Thread.backtrace(ctx, Backtracer.FUZZY).slice(0, n || 12);
          for (var i = 0; i < f.length; i++) {
            try {
              var m = Process.findModuleByAddress(f[i]);
              r.push(m ? (m.name + '+0x' + f[i].sub(m.base).toInt32().toString(16)) : ('' + f[i]));
            } catch (e) { r.push('?'); }
          }
        } catch (e) { r.push('bt-err:' + e); }
        return r;
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. 委托对象读取点（[r14+0x148]）
        try {
          Interceptor.attach(A(0xFD2612), {
            onEnter: function () {
              c.deleg++;
              var v = this.context.r14.isNull() ? null : this.context.r14.add(0x148).readPointer();
              if (c.deleg <= 4) L({ k: 'DELEG-LOAD', n: c.deleg,
                r14: this.context.r14.toString(),
                f148: (v === null) ? 'NO-R14' : (v.isNull() ? 'NULL' : v.toString()) });
            }
          });
        } catch (e) { L({ k: 'arm-fail', n: 'deleg', e: '' + e }); }

        // 2. 委托调用点
        try {
          Interceptor.attach(A(0xFD2646), {
            onEnter: function (args) {
              c.invoke++;
              if (c.invoke <= 4) {
                var r = { k: 'INVOKE', n: c.invoke, rcx: args[0].toString(), rdx: args[1].toString() };
                // sExt 是 StringWrapper（16B，栈上）：xmm0 结构无法直读，先记字节
                try {
                  r.sext = args[1].readByteArray(16);
                  r.sextHex = '';
                  var b = new Uint8Array(r.sext);
                  for (var i = 0; i < b.length; i++) r.sextHex += (b[i] < 16 ? '0' : '') + b[i].toString(16);
                  delete r.sext;
                } catch (e) { r.sextErr = '' + e; }
                L(r);
              }
            }
          });
          L({ k: 'arm', n: '委托调用@0xFD2646', rva: '0xfd2646' });
        } catch (e) { L({ k: 'arm-fail', n: 'invoke', e: '' + e }); }

        // 3. 委托返回点 —— 读 eax（委托返回值 int）
        try {
          Interceptor.attach(A(0xFD264B), {
            onEnter: function () {
              c.ret++;
              if (c.ret <= 4) L({ k: 'DELEG-RET', n: c.ret,
                eax: this.context.rax.toInt32(), raxFull: this.context.rax.toString() });
            }
          });
          L({ k: 'arm', n: '委托返回@0xFD264B', rva: '0xfd264b' });
        } catch (e) { L({ k: 'arm-fail', n: 'ret', e: '' + e }); }

        // 4. -9 分支判定点
        try {
          Interceptor.attach(A(0xFD2681), {
            onEnter: function () {
              c.m9++;
              if (c.m9 <= 4) L({ k: '-9-BRANCH', n: c.m9, cl: (this.context.rax.toInt32() & 0xff) });
            }
          });
          L({ k: 'arm', n: '-9判定@0xFD2681', rva: '0xfd2681' });
        } catch (e) { L({ k: 'arm-fail', n: 'm9', e: '' + e }); }

        // 5. CheckForceUpdate 返回
        try {
          Interceptor.attach(A(0xFD2832), {
            onEnter: function () {
              c.cfu++;
              if (c.cfu <= 4) L({ k: 'CFU-RET', n: c.cfu, al: (this.context.rax.toInt32() & 0xff) });
            }
          });
          L({ k: 'arm', n: 'CheckForceUpdate返回@0xFD2832', rva: '0xfd2832' });
        } catch (e) { L({ k: 'arm-fail', n: 'cfu', e: '' + e }); }

        // 6. 更新分支目标
        try {
          Interceptor.attach(A(0xFD2CA2), {
            onEnter: function () { c.up++; if (c.up <= 4) L({ k: 'UPD-BRANCH', n: c.up }); }
          });
          L({ k: 'arm', n: '更新分支@0xFD2CA2', rva: '0xfd2ca2' });
        } catch (e) { L({ k: 'arm-fail', n: 'up', e: '' + e }); }

        // 7. InitGameServer 调用点
        try {
          Interceptor.attach(A(0xFD2A60), {
            onEnter: function (args) {
              c.init++;
              if (c.init <= 4) L({ k: 'INIT', n: c.init, rdx: args[1].toString() });
            }
          });
          L({ k: 'arm', n: 'InitGameServer调用@0xFD2A60', rva: '0xfd2a60' });
        } catch (e) { L({ k: 'arm-fail', n: 'init', e: '' + e }); }

        // 8. null 检查异常出口（HandleMessage 内所有 je 0xfd32b2 的落点）
        try {
          Interceptor.attach(A(0xFD32B2), {
            onEnter: function () {
              c.nullExit++;
              if (c.nullExit <= 4) L({ k: 'NULL-EXIT', n: c.nullExit, bt: bt(this.context, 14) });
            }
          });
          L({ k: 'arm', n: 'null出口@0xFD32B2', rva: '0xfd32b2' });
        } catch (e) { L({ k: 'arm-fail', n: 'nullexit', e: '' + e }); }

        // 9. IL2CPP 异常抛出辅助（0xFD32B2 调用的函数）
        try {
          Interceptor.attach(A(0x62F7D0), {
            onEnter: function () {
              c.exc++;
              if (c.exc <= 6) L({ k: 'EXC-RAISE', n: c.exc, bt: bt(this.context, 14) });
            }
          });
          L({ k: 'arm', n: '异常抛桩@0x62F7D0', rva: '0x62f7d0' });
        } catch (e) { L({ k: 'arm-fail', n: 'exc', e: '' + e }); }

        out.ok = true;
        out.note = 'armed108(观察)';
        out.log = globalThis.__L108;
        globalThis.__STAT108 = function () { return c; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L108;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain108 = function () {
      var a = globalThis.__L108 || [];
      globalThis.__L108 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT108 ? globalThis.__STAT108() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
