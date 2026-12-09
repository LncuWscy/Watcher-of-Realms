// 阶段58：实锤 double-free —— 记录两个释放点的对象地址
//
// 崩溃栈 #9 = 0x21FF668，其前两个释放调用：
//   0x21FF632  call [rip+0x1ccbba0]   ← 释放调用 1（rcx = 对象指针）
//   0x21FF662  call [rip+0x1ccbb70]   ← 释放调用 2
//   两者 GOT 槽相同（0x3ECB1D8），指向同一个 free 函数。
//
// 假设：第 2+ 个响应处理时，同一对象被释放两次（double-free），写坏堆。
//
// 本探针：在 0x21FF632 和 0x21FF662 记录每次释放的 rcx 地址，
//   并维护已释放地址集合，检测重复释放。
(function () {
  function apply(exportsObj) {
    exportsObj.arm58 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L58 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L58.push(o); return o; };

      var freed = {};          // 地址 -> 释放次数
      var seq = 0;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        function watch(rva, name) {
          try {
            Interceptor.attach(A(rva), {
              onEnter: function () {
                try {
                  var p = this.context.rcx;
                  var key = p.toString();
                  freed[key] = (freed[key] || 0) + 1;
                  seq++;
                  var rec = {
                    k: 'FREE',
                    at: name,
                    ptr: key,
                    n: seq,
                    times: freed[key]
                  };
                  if (freed[key] >= 2) {
                    rec.DOUBLE = true;
                  }
                  L(rec);
                } catch (e) { L({ k: 'free-err', e: '' + e }); }
              }
            });
            L({ k: 'arm', n: name, rva: '0x' + rva.toString(16) });
          } catch (e) {
            L({ k: 'arm-fail', n: name, e: '' + e });
          }
        }

        watch(0x21FF632, 'free@0x21FF632');
        watch(0x21FF662, 'free@0x21FF662');

        out.ok = true;
        out.note = 'armed58';
        out.log = globalThis.__L58;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L58;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain58 = function () {
      var a = globalThis.__L58 || [];
      globalThis.__L58 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
