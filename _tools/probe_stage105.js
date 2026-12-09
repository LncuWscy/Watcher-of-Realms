// 阶段105：最小侵入观测委托返回 + CheckForceUpdate 返回
//
// 只挂 2 个点（最小侵入，避免多 hook 干扰）：
//   1. 0xFD264B 委托调用返回后 → 读 rax（委托返回值 int）
//   2. 0xFD2832  CheckForceUpdate 返回后 → 读 al（0=无更新走InitGameServer，1=更新走CloseLoginSocket）
//
// 配合 probe55 强制触发 CheckUpgrade。
(function () {
  function apply(exportsObj) {
    exportsObj.arm105 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L105 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L105.push(o); return o; };

      var ga = null;
      var delegRet = 0, cfuRet = 0;
      var delegVals = [], cfuVals = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. 委托返回后 0xFD264B
        try {
          Interceptor.attach(A(0xFD264B), {
            onEnter: function () {
              delegRet++;
              var rax = this.context.rax.toInt32();
              delegVals.push(rax);
              if (delegRet <= 6) L({ k: 'DELEG-RET', n: delegRet, rax: rax });
            }
          });
          L({ k: 'arm', n: '委托返回@0xFD264B', rva: '0xfd264b' });
        } catch (e) { L({ k: 'arm-fail', n: 'deleg', e: '' + e }); }

        // 2. CheckForceUpdate 返回后 0xFD2832
        try {
          Interceptor.attach(A(0xFD2832), {
            onEnter: function () {
              cfuRet++;
              var al = this.context.rax.toInt32() & 0xff;
              cfuVals.push(al);
              if (cfuRet <= 6) L({ k: 'CFU-RET', n: cfuRet, al: al });
            }
          });
          L({ k: 'arm', n: 'CFU返回@0xFD2832', rva: '0xfd2832' });
        } catch (e) { L({ k: 'arm-fail', n: 'cfu', e: '' + e }); }

        // 3. InitGameServer 调用点（确认是否到达）
        var initHit = 0;
        try {
          Interceptor.attach(A(0xFD2A60), {
            onEnter: function () {
              initHit++;
              if (initHit <= 6) L({ k: 'INIT', n: initHit });
            }
          });
          L({ k: 'arm', n: 'InitGameServer@0xFD2A60', rva: '0xfd2a60' });
        } catch (e) { L({ k: 'arm-fail', n: 'init', e: '' + e }); }

        out.ok = true;
        out.note = 'armed105';
        out.log = globalThis.__L105;
        globalThis.__STAT105 = function () {
          return { delegRet: delegRet, cfuRet: cfuRet, initHit: initHit, delegVals: delegVals, cfuVals: cfuVals };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L105;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain105 = function () {
      var a = globalThis.__L105 || [];
      globalThis.__L105 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT105 ? globalThis.__STAT105() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
