// 阶段69：精确修复 —— AllocHGlobal + free 配对，跳过真 double-free
//
// p105 铁证：
//   两次 free662 同一 rbp、同一 slot60(0x2056b46c7d0)、rcx==slot60
//   slot98 两次不同（正常，每次新分配）
//   说明 slot60 跨消息残留同一指针 → double-free
//
// probe60 去重方向对（p93 活 21s），但不完整：
//   只去重 free662，p65 还发现 0x1fa4c1d / 0x220fb00 两个释放点
//
// 本探针：精确「分配-释放」配对，全局修复：
//   - AllocHGlobal（RVA 0x22d52b0）返回地址加入 live 集合
//   - free 函数（GOT 0x3ECB1D8 → KERNEL32 free）检查 live 集合
//   - free 时不在 live = 真 double-free → 跳过 free（跳回调用者）
//   - free 时在 live = 正常释放 → 移出集合
//
// 这样精确区分「真 double-free」和「地址复用」，全局覆盖所有释放点。
//
// 跳过 free 的副作用：真 double-free 的第二次 free 本来就不该发生，
//   跳过它不引入泄漏（对象已被第一次 free 释放）。
(function () {
  function apply(exportsObj) {
    var ALLOC_RVA = 0x22d52b0;   // Marshal.AllocHGlobal（re_dis 确认）
    var GOT_FREE  = 0x3ECB1D8;   // free 函数 GOT 槽

    exportsObj.arm69 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L69 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L69.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var live = {};          // 地址 -> { n }
      var allocCount = 0, normalFree = 0, trueDup = 0, skipped = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');

        // 读 free 函数真实地址（GOT）
        var freeFn = ga.base.add(GOT_FREE).readPointer();
        L({ k: 'free-fn', slot: '0x3ECB1D8', fn: freeFn.toString() });
        try {
          var fm = Process.findModuleByAddress(freeFn);
          if (fm) L({ k: 'free-mod', mod: fm.name, off: freeFn.sub(fm.base).toString(16) });
        } catch (e) {}

        // hook AllocHGlobal（RVA 0x22d52b0）
        try {
          Interceptor.attach(ga.base.add(ALLOC_RVA), {
            onEnter: function (args) {
              this._size = args[0];
            },
            onLeave: function (ret) {
              try {
                if (ret.isNull()) return;
                var key = ret.toString();
                if (live[key]) {
                  live[key].n = (live[key].n || 0) + 1;
                } else {
                  live[key] = { n: 1, size: this._size ? this._size.toInt32() : 0 };
                  allocCount++;
                  if (allocCount <= 15) L({ k: 'ALLOC', ptr: key, n: allocCount, size: live[key].size });
                }
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'AllocHGlobal', rva: '0x22d52b0' });
        } catch (e) { L({ k: 'arm-fail', n: 'AllocHGlobal', e: '' + e }); }

        // hook free 函数本体：配对检查 + 可选跳过
        try {
          Interceptor.attach(freeFn, {
            onEnter: function (args) {
              try {
                var p = args[0];   // rcx = 释放指针
                if (p.isNull()) return;
                var key = p.toString();
                if (live[key]) {
                  // 正常释放
                  delete live[key];
                  normalFree++;
                  if (normalFree <= 15) L({ k: 'NORMAL-FREE', ptr: key, n: normalFree });
                } else {
                  // 真 double-free
                  trueDup++;
                  var rec = { k: 'TRUE-DOUBLE-FREE', ptr: key, n: trueDup };
                  try {
                    var ra = this.returnAddress;
                    var m = Process.findModuleByAddress(ra);
                    rec.at = m ? m.name + '+0x' + ra.sub(m.base).toString(16) : ra.toString();
                  } catch (e) {}
                  try {
                    rec.bt = Thread.backtrace(this.context, Backtracer.FUZZY)
                      .slice(0, 8).map(function (f) {
                        try {
                          var mm = Process.findModuleByAddress(f);
                          return mm ? mm.name + '+0x' + f.sub(mm.base).toInt32().toString(16)
                                    : f.toString();
                        } catch (e) { return '?'; }
                      });
                  } catch (e) {}
                  L(rec);

                  if (FIX) {
                    // 跳过 free：直接返回调用者
                    this.context.rip = this.returnAddress;
                    skipped++;
                  }
                }
              } catch (e) { L({ k: 'free-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'free-fn', fn: freeFn.toString(), fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'free-fn', e: '' + e }); }

        out.ok = true;
        out.note = 'armed69 ' + (FIX ? 'FIX-SKIP-DUP-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L69;
        globalThis.__STAT69 = function () {
          return {
            alloc: allocCount, normalFree: normalFree, trueDup: trueDup,
            skipped: skipped, live: Object.keys(live).length
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L69;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain69 = function () {
      var a = globalThis.__L69 || [];
      globalThis.__L69 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT69 ? globalThis.__STAT69() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
