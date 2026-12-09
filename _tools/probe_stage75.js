// 阶段75：精确双点去重 —— free662 + GA+0x64a790（xlua free 封装）
//
// p113 教训：全局 RtlFreeHeap 去重是死路（地址复用 9 万次、系统 DLL 噪声）。
// 正确做法是精确 hook 两个已知 double-free 点：
//   A. free662 @ 0x21FF662（receiveCallback_imp 清理块，跨响应残留 slot60）
//   B. GA+0x64a790（xlua free 封装，probe73 抓到的第二个 double-free 源）
//
// 反汇编 GA+0x64a790（il2cpp free 封装）：
//   0x64a790  test rcx, rcx          ; rcx = 待释放指针
//   0x64a793  je 0x64a7cb
//   0x64a79a  mov r8, rcx
//   0x64a7a6  call RtlFreeHeap       ; 释放 rcx
//   0x64a7ac  test eax, eax
//   0x64a7cb  ret
//
// 修复：hook 0x64a790 入口，维护 freed 集合：
//   - 若 rcx 已释放过 → 直接返回（跳过 double-free）
//   - 否则标记为已释放，正常执行
//
// 同时 free662 去重（probe71 逻辑）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm75 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L75 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L75.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var freed662 = {}, freed64a = {};
      var skip662 = 0, skip64a = 0, normal662 = 0, normal64a = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // A. free662 去重（probe71 逻辑）
        try {
          Interceptor.attach(A(0x21FF662), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                if (p.isNull()) return;
                var key = p.toString();
                if (freed662[key]) {
                  if (FIX) this.context.rip = A(0x21FF668);
                  skip662++;
                  if (skip662 <= 5) L({ k: 'SKIP-662', ptr: key, n: skip662 });
                } else {
                  freed662[key] = 1;
                  normal662++;
                  if (normal662 <= 5) L({ k: 'NORMAL-662', ptr: key, n: normal662 });
                }
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'free662去重', rva: '0x21ff662', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: '662', e: '' + e }); }

        // B. GA+0x64a790（xlua free 封装）去重
        try {
          Interceptor.attach(A(0x64a790), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                if (p.isNull()) return;   // 走正常 je 0x64a7cb
                var key = p.toString();
                if (freed64a[key]) {
                  if (FIX) this.context.rip = this.returnAddress;  // 直接返回，跳过 free
                  skip64a++;
                  if (skip64a <= 5) L({ k: 'SKIP-64A', ptr: key, n: skip64a });
                } else {
                  freed64a[key] = 1;
                  normal64a++;
                  if (normal64a <= 5) L({ k: 'NORMAL-64A', ptr: key, n: normal64a });
                }
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'xlua-free去重', rva: '0x64a790', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: '64a', e: '' + e }); }

        out.ok = true;
        out.note = 'armed75 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L75;
        globalThis.__STAT75 = function () {
          return {
            normal662: normal662, skip662: skip662,
            normal64a: normal64a, skip64a: skip64a
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L75;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain75 = function () {
      var a = globalThis.__L75 || [];
      globalThis.__L75 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT75 ? globalThis.__STAT75() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
