// 阶段114：委托体内部卡点定位 —— 区分「真死循环」与「阻塞在某个调用」
//
// 已确立（全部 3/3 重复验证）：
//   probe110/113：HandleMessage 入口命中、Unpack 成功、委托体 0x1594DC0 进入 3 次，
//                 bodyRet=0（委托体从不返回）、ret/exit=0（HandleMessage 从不返回）、exc=0。
//   probe112：hook 0xFD2646 这条 call 会导致 hm=0 + 8.3~9.5s 退出 -> 该点不可 hook。
//
// 静态反汇编（dis_pe --scan 0x1594DC0 0x1595827，551 条指令）确认循环结构：
//   0x1595390  movsxd rsi, ebx                ; 索引
//   0x159539E  call 0x2d1b40                  ; C# 枚举器 MoveNext（内含 inc [rbx+8]）
//   0x15953A5  je 0x15956aa                   ; 枚举结束 -> 退出循环
//   0x15956A5  jmp 0x1595390                  ; ★ 回跳（正常迭代）
//   0x15956C2  jne 0x1595816                  ; 异常/非零分支
//   0x15957F0  ret                            ; 唯一正常返回
//
// 0x2D1B40 反汇编已证实它会 inc dword ptr [rbx+8]，即索引真的在递增，
// 所以「循环不推进」不成立。bodyRet=0 只能是：卡在循环体内部某个调用，或循环次数极大。
//
// 本探针严格保持 4 点以内、两两间距 > 0x60，且全部位于委托体内或入口（不改 0xFD26xx）：
//   BODY  0x1594DC0 委托体入口      （113 验证可挂）
//   ITER  0x1595390 循环头           （记录迭代次数与 ebx，判定是否推进）
//   CLR   0xBC55E0  循环尾唯一子调用（AddBunleOperationValue，若阻塞则到此为止）
//   RET   0x15957F0 委托体 ret       （判定是否走到正常返回）
//
// 判定：
//   ITER 次数巨大且 ebx 递增   -> 真长循环（数据量异常 / 死循环）
//   ITER 有次数、CLR 有次数、RET=0 且 ITER 停住 -> 卡在 CLR 这个调用内部
//   ITER 有次数、CLR=0         -> 卡在循环体 0x159539E~0x1595696 之间
(function () {
  function apply(exportsObj) {
    exportsObj.arm114 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L114 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L114.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { body: 0, iter: 0, clr: 0, ret: 0 };
      var ebxTrace = [];
      var lastIterT = 0, lastIterTid = 0;
      var maxIter = 200000;   // 硬上限，防止日志把内存打爆

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. 委托体入口
        try {
          Interceptor.attach(A(0x1594DC0), {
            onEnter: function () {
              c.body++;
              if (c.body <= 5) L({ k: 'BODY', n: c.body, tid: tid(), rcx: this.context.rcx.toString() });
            }
          });
          L({ k: 'arm', n: 'BODY@0x1594DC0' });
        } catch (e) { L({ k: 'arm-fail', n: 'body', e: '' + e }); }

        // 2. 循环头：记录迭代次数、ebx（索引）、时间间隔
        try {
          Interceptor.attach(A(0x1595390), {
            onEnter: function () {
              c.iter++;
              if (c.iter > maxIter) return;
              var now = Date.now() - T0;
              var ebx = this.context.rbx.toInt32();
              if (ebxTrace.length < 24) ebxTrace.push(ebx);
              if (c.iter <= 8 || (c.iter % 2000) === 0) {
                L({ k: 'ITER', n: c.iter, ebx: ebx, tid: tid(),
                    gapMs: lastIterT ? (now - lastIterT) : 0 });
              }
              lastIterT = now;
              lastIterTid = tid();
            }
          });
          L({ k: 'arm', n: 'ITER@0x1595390' });
        } catch (e) { L({ k: 'arm-fail', n: 'iter', e: '' + e }); }

        // 3. 循环尾唯一子调用（进入/返回都记，能直接看出是否阻塞在里面）
        try {
          Interceptor.attach(A(0xBC55E0), {
            onEnter: function () {
              c.clr++;
              if (c.clr <= 5) L({ k: 'CLR-IN', n: c.clr, tid: tid() });
            },
            onLeave: function () {
              if (c.clr <= 5) L({ k: 'CLR-RET', n: c.clr, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'CLR@0xBC55E0' });
        } catch (e) { L({ k: 'arm-fail', n: 'clr', e: '' + e }); }

        // 4. 委托体 ret
        try {
          Interceptor.attach(A(0x15957F0), {
            onEnter: function () {
              c.ret++;
              if (c.ret <= 5) L({ k: 'BODY-RET', n: c.ret, tid: tid(),
                rax: this.context.rax.toInt32() });
            }
          });
          L({ k: 'arm', n: 'RET@0x15957F0' });
        } catch (e) { L({ k: 'arm-fail', n: 'ret', e: '' + e }); }

        out.ok = true;
        out.note = 'armed114(委托体内四分)';
        out.log = globalThis.__L114;
        globalThis.__STAT114 = function () {
          return { body: c.body, iter: c.iter, clr: c.clr, ret: c.ret,
                   ebxFirst: ebxTrace.slice(0, 12), lastIterMs: lastIterT, lastIterTid: lastIterTid };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L114;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain114 = function () {
      var a = globalThis.__L114 || [];
      globalThis.__L114 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT114 ? globalThis.__STAT114() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
