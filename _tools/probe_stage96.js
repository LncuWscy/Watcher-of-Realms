// 阶段96：强制跳过 m_ParseLoginCheckUpgradeExtFunc 委托调用 —— 绕过 J→K 卡死
//
// 已定位（probe93/94/95）：HandleMessage 卡在 0xFD2646 的委托调用
// （Func<StringWrapper,int>.Invoke，即 m_ParseLoginCheckUpgradeExtFunc）。
//
// 反汇编 J→K：
//   FD2612 mov rcx,[r14+0x148]   ; rcx = 委托
//   FD2619 test rcx,rcx
//   FD261C je 0xfd2668           ; 委托 null → 跳（rax=r12=0）
//   FD2646 call 0x2a6ce00        ; ★ 卡死的委托调用
//   FD2668 mov rax,r12           ; 委托 null 的汇合点
//
// 本探针 hook 0xFD2646，直接把 rip 改到 0xFD2668，绕过委托调用，
// 等效于「委托为 null」，让执行流继续到 CheckForceUpdate → InitGameServer。
//
// 注意：跳过委托后，sExt 的解析结果不写入（这是扩展字段，登录主流程不需要）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm96 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L96 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L96.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var hit = 0, skipped = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0xFD2646), {
          onEnter: function () {
            hit++;
            var rec = { k: 'EXTFUNC', n: hit };
            if (FIX) {
              this.context.rip = A(0xFD2668);
              skipped++;
              rec.skipped = true;
            }
            if (hit <= 8) L(rec);
          }
        });
        L({ k: 'arm', n: '跳过ExtFunc@0xFD2646', rva: '0xfd2646', fix: FIX });

        // 观测 InitGameServer 是否被调用
        var initGameHit = 0;
        try {
          Interceptor.attach(A(0xFD2A60), {
            onEnter: function () {
              initGameHit++;
              if (initGameHit <= 5) L({ k: 'INITGAME', n: initGameHit });
            }
          });
          L({ k: 'arm', n: 'InitGameServer@0xFD2A60', rva: '0xfd2a60' });
        } catch (e) { L({ k: 'arm-fail', n: 'initgame', e: '' + e }); }

        out.ok = true;
        out.note = 'armed96 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L96;
        globalThis.__STAT96 = function () { return { hit: hit, skipped: skipped, initGameHit: initGameHit }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L96;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain96 = function () {
      var a = globalThis.__L96 || [];
      globalThis.__L96 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT96 ? globalThis.__STAT96() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
