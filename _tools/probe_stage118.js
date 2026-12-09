// 阶段118：尾调用真实目标抓取 —— 0x2E175A jmp rax 到底跳进了哪个方法
//
// 已确立（多次重复验证）：
//   probe116  0x2E1560 in/out = 2/0      -> 阻塞在本函数内
//   probe117  AssetValid 66/66、ThreadLocal.Value 35/35 全部正常进出
//             -> 不是这两个子调用阻塞；阻塞在 0x2E175A 的尾调用里
//
// 尾调用构造（dis_pe --scan，0x2E1731~0x2E175A）：
//   0x2E1731  mov rax, [rsi + 0x30]     ; rsi = 0x2E1560 入口的 r? 保存的 methodInfo/类指针
//   0x2E1735  mov r8,  [rax]            ; vtable
//   0x2E1738  mov rax, [r8]             ; 虚方法槽 0
//   0x2E173B  mov rdx, rdi              ; 参数2
//   0x2E173E  mov rcx, r9               ; this
//   0x2E1741~ restore regs
//   0x2E175A  jmp rax                   ; ★ 真正的调用
//   => 是多态虚调用，静态不可判定，必须运行时读。
//
// 本探针挂 2 点：0x2E175A（读 rax = 目标地址）+ 0x2E1560 入口（读 rsi 来源做对照）。
// 两点相距 > 0x100 字节且跨语义，安全。目标地址换算成 RVA 后可用 meta_lookup 反查方法名。
(function () {
  function apply(exportsObj) {
    exportsObj.arm118 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L118 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L118.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { fn: 0, tail: 0, tailTgt: [] };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 入口：记录 methodInfo / 类指针，供对照
        try {
          Interceptor.attach(A(0x2E1560), {
            onEnter: function () {
              c.fn++;
              if (c.fn <= 6) L({ k: 'FN-IN', n: c.fn, rcx: this.context.rcx.toString(),
                rdx: this.context.rdx.toString(), tid: tid() });
            }
          });
          L({ k: 'arm', n: 'FN@0x2E1560' });
        } catch (e) { L({ k: 'arm-fail', n: 'fn', e: '' + e }); }

        // 尾调用点：读 rax 即目标地址
        try {
          Interceptor.attach(A(0x2E175A), {
            onEnter: function () {
              c.tail++;
              var tgt = this.context.rax;
              var rva = '?';
              try {
                if (!tgt.isNull()) rva = '0x' + tgt.sub(ga.base).toInt32().toString(16).toUpperCase();
              } catch (e) { rva = 'ERR'; }
              if (c.tailTgt.length < 16) c.tailTgt.push(rva);
              if (c.tail <= 8) L({ k: 'TAIL', n: c.tail, tgt: tgt.toString(), rva: rva,
                rsi: this.context.rsi.toString(), tid: tid() });
            }
          });
          L({ k: 'arm', n: '尾调用@0x2E175A' });
        } catch (e) { L({ k: 'arm-fail', n: 'tail', e: '' + e }); }

        out.ok = true;
        out.note = 'armed118(尾调用目标抓取)';
        out.log = globalThis.__L118;
        globalThis.__STAT118 = function () {
          return { fn: c.fn, tail: c.tail, targets: c.tailTgt };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L118;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain118 = function () {
      var a = globalThis.__L118 || [];
      globalThis.__L118 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT118 ? globalThis.__STAT118() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
