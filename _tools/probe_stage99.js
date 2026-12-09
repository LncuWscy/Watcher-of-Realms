// 阶段99：读 m_ParseLoginCheckUpgradeExtFunc 委托的 method_ptr + 反查函数地址
//
// 阶段54 已证：HandleMessage 卡死在委托调用 0xFD2646。
// 委托布局（.NET Delegate）：
//   method_ptr@0x10（实际函数指针）
//   invoke_impl@0x18
//   m_target@0x20
//   method@0x28
//
// 本探针 hook J 点 0xFD2609，读 r14+0x148 委托对象的所有字段，
// 特别是 method_ptr，反查它落在哪个模块。
(function () {
  function apply(exportsObj) {
    exportsObj.arm99 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L99 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L99.push(o); return o; };

      var ga = null;
      var hit = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0xFD2609), {
          onEnter: function () {
            hit++;
            try {
              var r14 = this.context.r14;
              var rec = { k: 'DELEG', n: hit };
              if (r14.isNull()) { rec.r14 = 'NULL'; }
              else {
                rec.r14 = r14.toString();
                var d = r14.add(0x148).readPointer();
                if (d.isNull()) { rec.deleg = 'NULL'; }
                else {
                  rec.deleg = d.toString();
                  var mp = d.add(0x10).readPointer();
                  rec.method_ptr = mp.isNull() ? 'NULL' : mp.toString();
                  var tgt = d.add(0x20).readPointer();
                  rec.m_target = tgt.isNull() ? 'NULL' : tgt.toString();
                  var m = d.add(0x28).readPointer();
                  rec.method = m.isNull() ? 'NULL' : m.toString();
                  // 反查 method_ptr 所在模块
                  if (!mp.isNull()) {
                    try {
                      var mod = Process.findModuleByAddress(mp);
                      if (mod) {
                        rec.method_ptr_module = mod.name;
                        rec.method_ptr_off = '0x' + mp.sub(mod.base).toInt32().toString(16);
                        // 若是 GameAssembly，换算 RVA
                        if (mod.name === 'GameAssembly.dll') {
                          rec.method_ptr_rva = '0x' + mp.sub(ga.base).toInt32().toString(16);
                        }
                      }
                    } catch (e) { rec.method_ptr_module = 'ERR'; }
                  }
                }
              }
              if (hit <= 5) L(rec);
            } catch (e) { L({ k: 'err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: '读委托method_ptr', rva: '0xfd2609' });

        out.ok = true;
        out.note = 'armed99';
        out.log = globalThis.__L99;
        globalThis.__STAT99 = function () { return { hit: hit }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L99;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain99 = function () {
      var a = globalThis.__L99 || [];
      globalThis.__L99 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT99 ? globalThis.__STAT99() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
