// 阶段106：单点 hook CheckForceUpdate 返回 —— 读 al 确认更新分支
//
// 最小侵入：只挂 0xFD2832（CheckForceUpdate 返回后 test al,al 之后）。
// 配合 probe86（根治崩溃）+ sExt 非空 + probe82（观测 cu）。
//
// 反汇编：
//   FD282D call 0xfd1320   CheckForceUpdate
//   FD2832 test al,al      ← hook 这里，读 al
//   FD2834 jne 0xfd2ca2    al=1 → CloseLoginSocket（更新分支）
//   FD2A60 call InitGameServer  al=0 → 连游戏服
//
// 读 rax 低 8 位 = al。
(function () {
  function apply(exportsObj) {
    exportsObj.arm106 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L106 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L106.push(o); return o; };

      var ga = null;
      var cfuRet = 0, initHit = 0;
      var cfuVals = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // CheckForceUpdate 返回后
        try {
          Interceptor.attach(A(0xFD2832), {
            onEnter: function () {
              cfuRet++;
              var al = this.context.rax.toInt32() & 0xff;
              cfuVals.push(al);
              if (cfuRet <= 8) L({ k: 'CFU-RET', n: cfuRet, al: al });
            }
          });
          L({ k: 'arm', n: 'CFU返回@0xFD2832', rva: '0xfd2832' });
        } catch (e) { L({ k: 'arm-fail', n: 'cfu', e: '' + e }); }

        // InitGameServer 调用点
        try {
          Interceptor.attach(A(0xFD2A60), {
            onEnter: function () {
              initHit++;
              if (initHit <= 8) L({ k: 'INIT', n: initHit });
            }
          });
          L({ k: 'arm', n: 'InitGameServer@0xFD2A60', rva: '0xfd2a60' });
        } catch (e) { L({ k: 'arm-fail', n: 'init', e: '' + e }); }

        out.ok = true;
        out.note = 'armed106';
        out.log = globalThis.__L106;
        globalThis.__STAT106 = function () { return { cfuRet: cfuRet, initHit: initHit, cfuVals: cfuVals }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L106;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain106 = function () {
      var a = globalThis.__L106 || [];
      globalThis.__L106 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT106 ? globalThis.__STAT106() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
