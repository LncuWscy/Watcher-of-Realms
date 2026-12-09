// 阶段86：清理块三槽（slot38/60/98）观测 + 清空 —— 补阶段63 漏掉的 slot38
//
// 阶段63 只在 0x21FF668 清 slot60/slot98，两个致命缺陷：
//   1. 时机太晚：0x21FF668 之前 free632(0x21FF632)/free662(0x21FF662) 已执行完
//   2. 漏掉 slot38：0x21FF668 读的正是 [rbp+0x38]，非零则跳 0x2200631 错误清理路径
//
// 反汇编确认清理块顺序（两入口汇聚点 0x21FF60C）：
//   入口1：0x21FF5A0 → 0x21FF5B7 jmp 0x21FF60C（rsi 为解密前残留）
//   入口2：0x21FF5B9 → 0x21FF605 mov rsi,[rbp+0x98] → 0x21FF60C
//   0x21FF60C  test rsi,rsi / je 0x21FF638        ← free slot98 (rsi)
//   0x21FF638  mov rbx,[rbp+0x60] / test / je 0x21FF668  ← free slot60 (rbx)
//   0x21FF668  mov rax,[rbp+0x38] / test / jne 0x2200631  ← 读 slot38（悬空则错误路径）
//
// 关键：slot38 在入口2（0x21FF5EF）被赋值为 [rbp+0x10]，而 [rbp+0x10] 是
// 跨迭代残留的 ReturnMsg 指针（use-after-free）。
//
// 本探针在汇聚点 0x21FF60C（任何 free 之前）：
//   OBSERVE：记录三槽原值（哪些槽残留非零悬空指针）
//   FIX：清空三槽 + 置 rsi=0，让 free632/free662/后续读全部走安全路径
(function () {
  function apply(exportsObj) {
    exportsObj.arm86 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L86 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L86.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var hit = 0;
      var slot38Seen = {}, slot60Seen = {}, slot98Seen = {};
      var cleared38 = 0, cleared60 = 0, cleared98 = 0, rsiCleared = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0x21FF60C), {
          onEnter: function () {
            try {
              hit++;
              var rbp = this.context.rbp;
              var v38 = rbp.add(0x38).readPointer();
              var v60 = rbp.add(0x60).readPointer();
              var v98 = rbp.add(0x98).readPointer();
              var rsi = this.context.rsi;

              var rec = { k: 'CLEAN', n: hit };
              rec.s38 = v38.isNull() ? 'NULL' : v38.toString();
              rec.s60 = v60.isNull() ? 'NULL' : v60.toString();
              rec.s98 = v98.isNull() ? 'NULL' : v98.toString();
              rec.rsi = rsi.isNull() ? 'NULL' : rsi.toString();

              if (!v38.isNull()) { slot38Seen[v38.toString()] = (slot38Seen[v38.toString()] || 0) + 1; rec.s38Dup = slot38Seen[v38.toString()] > 1; }
              if (!v60.isNull()) { slot60Seen[v60.toString()] = (slot60Seen[v60.toString()] || 0) + 1; rec.s60Dup = slot60Seen[v60.toString()] > 1; }
              if (!v98.isNull()) { slot98Seen[v98.toString()] = (slot98Seen[v98.toString()] || 0) + 1; rec.s98Dup = slot98Seen[v98.toString()] > 1; }

              if (FIX) {
                if (!v38.isNull()) { rbp.add(0x38).writePointer(ptr(0)); cleared38++; }
                if (!v60.isNull()) { rbp.add(0x60).writePointer(ptr(0)); cleared60++; }
                if (!v98.isNull()) { rbp.add(0x98).writePointer(ptr(0)); cleared98++; }
                if (!rsi.isNull()) { this.context.rsi = ptr(0); rsiCleared++; }
                rec.fix = true;
              }

              if (hit <= 12) L(rec);
            } catch (e) { L({ k: 'clean-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: '清理块三槽观测/清空', rva: '0x21ff60c', fix: FIX });

        out.ok = true;
        out.note = 'armed86 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L86;
        globalThis.__STAT86 = function () {
          return {
            hit: hit,
            cleared38: cleared38, cleared60: cleared60, cleared98: cleared98, rsiCleared: rsiCleared,
            slot38Distinct: Object.keys(slot38Seen).length,
            slot60Distinct: Object.keys(slot60Seen).length,
            slot98Distinct: Object.keys(slot98Seen).length
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L86;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain86 = function () {
      var a = globalThis.__L86 || [];
      globalThis.__L86 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT86 ? globalThis.__STAT86() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
