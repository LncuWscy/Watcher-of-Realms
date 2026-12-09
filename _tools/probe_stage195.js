// 阶段195：运行时反查越界数组所属对象的真实类型
//
// 【已确证的越界链】
//   OnGameSocketConnect(0x16D3560)
//     0x16D3870  call 0x2ED9CB0   Singleton<T>.get_Instance
//     0x16D387E  mov rsi, [rax + 0x10]
//     0x16D3B47  mov rax, [rsi + 0xD0]     ★ 该数组 Length == 0
//     0x16D3B4E  movsxd rcx, [rdi + 0x3C]  index
//     0x16D3B5B  cmp ecx, [rax + 0x18]
//     0x16D3B5E  jae 0x16D415B             → ThrowArgumentOutOfRange
//   probe194 直读：idx=0, len=0 → 必越界
//
// 【本探针】在 0x16D387E 处拿 [rax+0x10] 这个对象，
//   读它的 il2cpp class（obj->klass 在 +0 位置），
//   再用 class 的 name 字段（+0x10）打印类型名，
//   从而确定 [rsi+0xD0]/[rsi+0xD8] 属于哪个管理器、是什么表。
(function () {
  function apply(exportsObj) {
    exportsObj.arm195 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L195 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L195.push(o); return o;
      };
      var c = { n: 0 };
      var named = [];

      function klassName(objPtr) {
        try {
          if (!objPtr || objPtr.isNull()) return 'NULL';
          var klass = objPtr.readPointer();
          if (klass.isNull()) return 'no-klass';
          // Il2CppClass: +0x10 char* name
          var np = klass.add(0x10).readPointer();
          if (np.isNull()) return 'no-name';
          return np.readUtf8String();
        } catch (e) {
          return 'ERR ' + e;
        }
      }

      function arrLen(p) {
        try {
          if (!p || p.isNull()) return -1;
          return p.add(0x18).readS32();
        } catch (e) {
          return -2;
        }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 0x16D387E 之后（此时 rax 仍是 Singleton 实例）
        Interceptor.attach(A(0x16D387E), {
          onEnter: function () {
            c.n++;
            var sing = this.context.rax;
            var nm = klassName(sing);
            var inner = null, innerName = '?';
            try { inner = sing.add(0x10).readPointer(); } catch (e) {}
            innerName = klassName(inner);
            var lenD0 = -1, lenD8 = -1;
            try { if (inner && !inner.isNull()) { lenD0 = arrLen(inner.add(0xd0).readPointer()); } } catch (e) {}
            try { if (inner && !inner.isNull()) { lenD8 = arrLen(inner.add(0xd8).readPointer()); } } catch (e) {}
            if (named.length < 8) named.push(nm);
            L({ k: 'SINGLETON', n: c.n, singletonClass: nm, innerClass: innerName,
              len_D0: lenD0, len_D8: lenD8 });
          }
        });
        L({ k: 'arm', n: 'SINGLETON@0x16D387E' });

        out.ok = true;
        out.note = 'armed195(对象类型反查)';
        out.log = globalThis.__L195;
        globalThis.__STAT195 = function () {
          return { n: c.n, classes: named.slice(0, 8) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L195;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain195 = function () {
      var a = globalThis.__L195 || [];
      globalThis.__L195 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT195 ? globalThis.__STAT195() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
