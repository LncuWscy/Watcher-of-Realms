// 阶段65：AllocHGlobal + IL2CPP free 精确配对，一次定位所有 double-free
//
// 反汇编确认：
//   free632 = call [rip+0x1ccbba0] → GOT 0x3ECB1D8
//   free662 = call [rip+0x1ccbb70] → GOT 0x3ECB1D8
//   两者是同一个 free 函数（同一个 GOT 槽）
//   0x21FF4A1 call 0x1822d52b0 = Marshal.AllocHGlobal（输入缓冲）
//
// p96（去重 free662）仍崩 → 还有别的 double-free 源
// p101（跳过 free662）卡住 → free662 第一次 free 是必要的
//
// 本探针：hook AllocHGlobal + free 函数本体，建立精确配对：
//   - AllocHGlobal 返回的地址加入 live 集合
//   - free 时若地址不在 live 集合 → 真 double-free（记录 returnAddress 定位调用点）
//   - free 时若在 live 集合 → 正常释放，移出
//   - 同时记录 free632/free662 两个调用点的释放情况
//
// 这样能区分：
//   (a) 地址复用（free 后重新 alloc 拿到同一地址）→ 正常，不算 dup
//   (b) 真 double-free（没 re-alloc 就再次 free）→ 记录，定位调用点
(function () {
  function apply(exportsObj) {
    exportsObj.arm65 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L65 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L65.push(o); return o; };

      var ga = null;
      var live = {};          // 地址 -> { n: 分配次数, from: 'AllocHGlobal' }
      var trueDup = 0;
      var normalFree = 0;
      var freed632 = {}, freed662 = {};
      var allocCount = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');

        // 读 GOT 0x3ECB1D8 → 运行时 free 函数地址
        var freeFn = ga.base.add(0x3ECB1D8).readPointer();
        L({ k: 'got', n: 'free-fn', slot: '0x3ECB1D8', fn: freeFn.toString() });
        try {
          var fm = Process.findModuleByAddress(freeFn);
          if (fm) L({ k: 'free-mod', mod: fm.name, off: freeFn.sub(fm.base).toString(16) });
        } catch (e) {}

        // ---- hook Marshal.AllocHGlobal (0x1822d52b0) ----
        try {
          Interceptor.attach(ga.base.add(0x1822d52b0), {
            onEnter: function (args) {
              this._size = args[0];
            },
            onLeave: function (ret) {
              if (ret.isNull()) return;
              var key = ret.toString();
              if (live[key]) {
                // 地址复用：free 后重新 alloc 拿到同一地址
                live[key].n = (live[key].n || 0) + 1;
                live[key].reused = true;
                L({ k: 'ALLOC-REUSE', ptr: key, n: live[key].n, size: this._size ? this._size.toInt32() : 0 });
              } else {
                live[key] = { n: 1, size: this._size ? this._size.toInt32() : 0 };
                allocCount++;
                if (allocCount <= 12) L({ k: 'ALLOC', ptr: key, n: allocCount, size: live[key].size });
              }
            }
          });
          L({ k: 'arm', n: 'Marshal.AllocHGlobal', rva: '0x1822d52b0' });
        } catch (e) { L({ k: 'arm-fail', n: 'AllocHGlobal', e: '' + e }); }

        // ---- hook free 函数本体（GOT 0x3ECB1D8 指向） ----
        try {
          Interceptor.attach(freeFn, {
            onEnter: function (args) {
              try {
                var p = args[0];   // rcx = 被释放指针
                if (p.isNull()) return;
                var key = p.toString();
                var ra = this.returnAddress;
                var rva = null;
                try { rva = ra.sub(ga.base).toInt32(); } catch (e) {}

                // 记录调用点
                var callSite = 'other';
                if (rva === 0x21FF638) callSite = 'free632';       // free 后返回地址是下一条
                else if (rva === 0x21FF668) callSite = 'free662';
                else callSite = '0x' + (rva >= 0 ? rva.toString(16) : 'ext');

                if (callSite === 'free632') freed632[key] = (freed632[key] || 0) + 1;
                if (callSite === 'free662') freed662[key] = (freed662[key] || 0) + 1;

                if (live[key]) {
                  // 正常释放
                  delete live[key];
                  normalFree++;
                  if (normalFree <= 12) L({ k: 'NORMAL-FREE', ptr: key, at: callSite, n: normalFree });
                } else {
                  // 真 double-free：不在 live 集合里
                  trueDup++;
                  var rec = { k: 'TRUE-DOUBLE-FREE', ptr: key, at: callSite, n: trueDup };
                  try {
                    rec.bt = Thread.backtrace(this.context, Backtracer.FUZZY)
                      .slice(0, 10).map(function (f) {
                        try {
                          var m = Process.findModuleByAddress(f);
                          return m ? m.name + '+0x' + f.sub(m.base).toInt32().toString(16)
                                   : f.toString();
                        } catch (e) { return '?'; }
                      });
                  } catch (e) {}
                  L(rec);
                }
              } catch (e) { L({ k: 'free-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'free-fn', fn: freeFn.toString() });
        } catch (e) { L({ k: 'arm-fail', n: 'free-fn', e: '' + e }); }

        out.ok = true;
        out.note = 'armed65';
        out.log = globalThis.__L65;
        globalThis.__STAT65 = function () {
          return {
            alloc: allocCount, normalFree: normalFree, trueDup: trueDup,
            live: Object.keys(live).length,
            f632: Object.keys(freed632).length,
            f632dup: Object.keys(freed632).filter(function (k) { return freed632[k] >= 2; }).length,
            f662: Object.keys(freed662).length,
            f662dup: Object.keys(freed662).filter(function (k) { return freed662[k] >= 2; }).length
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L65;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain65 = function () {
      var a = globalThis.__L65 || [];
      globalThis.__L65 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT65 ? globalThis.__STAT65() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
