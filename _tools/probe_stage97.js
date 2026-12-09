// 阶段97：HandleMessage J 点读 r14 —— 确认是否 r14=null 导致异常退出
//
// probe93 已证 J(0xFD2609) 命中，但 p94/p95 委托调用点(0xFD2646)和 K(0xFD2687)
// 都零命中。唯一合理解释：r14=null → 0xFD260C je 0xfd32b2 异常退出。
//
// r14 = [单例+0x10] = LoginServerInfo（m_loginServerInfo）。
// 若 LoginServerInfo 未初始化，r14=null。
//
// 本探针在 0xFD2609 读 r14，在 0xFD32B2（异常退出）打点确认。
(function () {
  function apply(exportsObj) {
    exportsObj.arm97 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L97 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L97.push(o); return o; };

      var ga = null;
      var hitJ = 0, hitExc = 0, hitK = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // J 点：读 r14
        try {
          Interceptor.attach(A(0xFD2609), {
            onEnter: function () {
              hitJ++;
              var r14 = this.context.r14;
              var rec = {
                k: 'J-R14', n: hitJ,
                r14: r14.isNull() ? 'NULL' : r14.toString()
              };
              if (!r14.isNull()) {
                try { rec.f148 = r14.add(0x148).readPointer().isNull() ? 'NULL' : r14.add(0x148).readPointer().toString(); } catch (e) {}
              }
              if (hitJ <= 6) L(rec);
            }
          });
          L({ k: 'arm', n: 'J点0xFD2609', rva: '0xfd2609' });
        } catch (e) { L({ k: 'arm-fail', n: 'J', e: '' + e }); }

        // 异常退出点
        try {
          Interceptor.attach(A(0xFD32B2), {
            onEnter: function () {
              hitExc++;
              if (hitExc <= 6) L({ k: 'EXC-EXIT', n: hitExc });
            }
          });
          L({ k: 'arm', n: '异常退出0xFD32B2', rva: '0xfd32b2' });
        } catch (e) { L({ k: 'arm-fail', n: 'exc', e: '' + e }); }

        // K 点
        try {
          Interceptor.attach(A(0xFD2687), {
            onEnter: function () {
              hitK++;
              if (hitK <= 6) L({ k: 'K', n: hitK });
            }
          });
          L({ k: 'arm', n: 'K点0xFD2687', rva: '0xfd2687' });
        } catch (e) { L({ k: 'arm-fail', n: 'K', e: '' + e }); }

        out.ok = true;
        out.note = 'armed97';
        out.log = globalThis.__L97;
        globalThis.__STAT97 = function () { return { hitJ: hitJ, hitExc: hitExc, hitK: hitK }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L97;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain97 = function () {
      var a = globalThis.__L97 || [];
      globalThis.__L97 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT97 ? globalThis.__STAT97() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
