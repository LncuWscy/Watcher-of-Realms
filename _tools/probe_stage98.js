// 阶段98：一次运行同时打 J/委托调用/委托返回/K/异常退出 —— 消除时序干扰
//
// 历史矛盾：probe93(J命中,K零命中) + probe97(r14非null,委托非null,hitExc=0)
// vs probe94(委托调用点零命中)。问题在于 probe94 那次 CheckUpgrade 可能没触发。
//
// 本探针一次运行打全部关键点：
//   J   0xFD2609  test r14,r14
//   E1  0xFD261C  je 0xfd2668（委托null跳转）
//   CALL 0xFD2646  call 0x2a6ce00（委托调用）
//   RET 0xFD264B  call 返回后
//   J8  0xFD2668  mov rax,r12（委托null汇合）
//   K   0xFD2687  test rax,rax
//   EXC 0xFD32B2  异常退出
//
// 读 r14、rcx(委托)、[rbp+0xb8](CheckUpgrade_SC)。
(function () {
  function apply(exportsObj) {
    exportsObj.arm98 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L98 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L98.push(o); return o; };

      var ga = null;
      var cnt = {};

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        function mk(rva, name, fn) {
          try {
            Interceptor.attach(A(rva), {
              onEnter: function () {
                cnt[name] = (cnt[name] || 0) + 1;
                var rec = { k: name, n: cnt[name] };
                if (fn) { try { fn.call(this, rec); } catch (e) { rec.e = '' + e; } }
                if (cnt[name] <= 5) L(rec);
              }
            });
          } catch (e) { L({ k: 'arm-fail', n: name, e: '' + e }); }
        }

        mk(0xFD2609, 'J', function (r) {
          r.r14 = this.context.r14.isNull() ? 'NULL' : this.context.r14.toString();
        });
        mk(0xFD261C, 'JE-DELEG-NULL', function (r) {
          r.rcx = this.context.rcx.isNull() ? 'NULL' : this.context.rcx.toString();
        });
        mk(0xFD2646, 'CALL-DELEG', function (r) {
          r.rcx = this.context.rcx.isNull() ? 'NULL' : this.context.rcx.toString();
          r.rdx = this.context.rdx.isNull() ? 'NULL' : this.context.rdx.toString();
          var rbp = this.context.rbp;
          try {
            var obj = rbp.add(0xb8).readPointer();
            r.obj_b8 = obj.isNull() ? 'NULL' : obj.toString();
          } catch (e) { r.obj_b8 = 'ERR'; }
        });
        mk(0xFD264B, 'DELEG-RET', function (r) {
          r.rax = this.context.rax.isNull() ? 'NULL' : this.context.rax.toString();
        });
        mk(0xFD2668, 'J8', function (r) {});
        mk(0xFD2687, 'K', function (r) {
          r.rax = this.context.rax.isNull() ? 'NULL' : this.context.rax.toString();
        });
        mk(0xFD32B2, 'EXC');

        L({ k: 'arm', n: 'J→K全点打点7点' });

        out.ok = true;
        out.note = 'armed98';
        out.log = globalThis.__L98;
        globalThis.__STAT98 = function () { return cnt; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L98;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain98 = function () {
      var a = globalThis.__L98 || [];
      globalThis.__L98 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT98 ? globalThis.__STAT98() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
