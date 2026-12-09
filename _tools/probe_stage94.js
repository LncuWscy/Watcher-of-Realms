// 阶段94：观测 m_ParseLoginCheckUpgradeExtFunc 委托调用 —— 定位卡死
//
// 卡死点已定位（probe93）：HandleMessage 卡在 J(0xFD2609) 到 K(0xFD2687) 之间。
// 反汇编：
//   FD2612  mov rcx,[r14+0x148]   ; rcx = m_ParseLoginCheckUpgradeExtFunc 委托
//   FD2619  test rcx,rcx / je 0xfd2668
//   FD262E  movups xmm0,[rax+0x110] ; [rbp+0xb8]=CheckUpgrade_SC, +0x110=sExt
//   FD2635  movaps [rsp+0x50],xmm0  ; 参数 StringWrapper
//   FD2646  call 0x2a6ce00          ; Func<StringWrapper,int>.Invoke
//
// Delegate 布局（dump.cs）：
//   method_ptr@0x10, invoke_impl@0x18, m_target@0x20, method@0x28
//
// 本探针 hook 0xFD2646（call 前），读委托对象字段 + StringWrapper 参数内容。
(function () {
  function apply(exportsObj) {
    exportsObj.arm94 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L94 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L94.push(o); return o; };

      var ga = null;
      var hit = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // hook 0xFD2646（call 0x2a6ce00 前）
        Interceptor.attach(A(0xFD2646), {
          onEnter: function () {
            hit++;
            try {
              var r14 = this.context.r14;
              var rcx = this.context.rcx;  // 委托对象
              var rdx = this.context.rdx;  // StringWrapper 参数（[rsp+0x50] 的拷贝）
              var rec = {
                k: 'EXTFUNC-CALL', n: hit,
                r14: r14.isNull() ? 'NULL' : r14.toString(),
                delegate: rcx.isNull() ? 'NULL' : rcx.toString(),
                arg: rdx.isNull() ? 'NULL' : rdx.toString()
              };
              if (!rcx.isNull()) {
                try {
                  rec.method_ptr = rcx.add(0x10).readPointer().toString();
                  rec.m_target = rcx.add(0x20).readPointer().isNull() ? 'NULL' : rcx.add(0x20).readPointer().toString();
                  rec.method = rcx.add(0x28).readPointer().toString();
                } catch (e) { rec.delegate_read = 'ERR'; }
              }
              // 读 r14+0x148 委托字段
              if (!r14.isNull()) {
                try {
                  var d = r14.add(0x148).readPointer();
                  rec.field148 = d.isNull() ? 'NULL' : d.toString();
                } catch (e) { rec.field148_read = 'ERR'; }
              }
              if (hit <= 6) L(rec);
            } catch (e) { L({ k: 'err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'ExtFunc调用点0xFD2646', rva: '0xfd2646' });

        out.ok = true;
        out.note = 'armed94';
        out.log = globalThis.__L94;
        globalThis.__STAT94 = function () { return { hit: hit }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L94;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain94 = function () {
      var a = globalThis.__L94 || [];
      globalThis.__L94 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT94 ? globalThis.__STAT94() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
