// 阶段87：观测 HandleMessage(CheckUpgrade_SC) 内部路径 —— 定位 initGame=0 的分支
//
// 已知调用链（反汇编）：
//   HandleMessage 0xFD20A0
//     0xFD2250 call 0x1aab640 (Unpack) → 0xFD2255 test al,al / je 0xFD3282
//     0xFD282D call 0xfd1320   (CheckForceUpdate)
//        → 0xFD2832 test al,al / jne 0xFD2CA2 (true=CloseLoginSocket)
//     0xFD2A60 call 0xfd16e0   (InitGameServer)
//
// 本探针 hook 三个关键点，读 al/返回值：
//   1. 0xFD2255  Unpack 后（al = Unpack 是否成功）
//   2. 0xFD2832  CheckForceUpdate 后（al = 是否需要更新）
//   3. 0xFD2A60  InitGameServer 调用点（是否到达）
// 只读观测。
(function () {
  function apply(exportsObj) {
    exportsObj.arm87 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L87 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L87.push(o); return o; };

      var ga = null;
      var unpackRet = 0, forceUpdRet = 0, initGameHit = 0;
      var unpackAl = [], forceUpdAl = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. Unpack 后 0xFD2255（al = Unpack 返回值）
        try {
          Interceptor.attach(A(0xFD2255), {
            onEnter: function () {
              unpackRet++;
              var al = this.context.rax.toInt32() & 0xff;
              unpackAl.push(al);
              if (unpackRet <= 8) L({ k: 'UNPACK-RET', n: unpackRet, al: al });
            }
          });
          L({ k: 'arm', n: 'Unpack后0xFD2255', rva: '0xfd2255' });
        } catch (e) { L({ k: 'arm-fail', n: 'unpack', e: '' + e }); }

        // 2. CheckForceUpdate 后 0xFD2832（al = 是否需要更新）
        try {
          Interceptor.attach(A(0xFD2832), {
            onEnter: function () {
              forceUpdRet++;
              var al = this.context.rax.toInt32() & 0xff;
              forceUpdAl.push(al);
              if (forceUpdRet <= 8) L({ k: 'FORCE-UPD-RET', n: forceUpdRet, al: al });
            }
          });
          L({ k: 'arm', n: 'CheckForceUpdate后0xFD2832', rva: '0xfd2832' });
        } catch (e) { L({ k: 'arm-fail', n: 'forceupd', e: '' + e }); }

        // 3. InitGameServer 调用点 0xFD2A60
        try {
          Interceptor.attach(A(0xFD2A60), {
            onEnter: function () {
              initGameHit++;
              if (initGameHit <= 8) L({ k: 'INITGAME-CALL', n: initGameHit });
            }
          });
          L({ k: 'arm', n: 'InitGameServer调用点0xFD2A60', rva: '0xfd2a60' });
        } catch (e) { L({ k: 'arm-fail', n: 'initgame', e: '' + e }); }

        out.ok = true;
        out.note = 'armed87';
        out.log = globalThis.__L87;
        globalThis.__STAT87 = function () {
          return {
            unpackRet: unpackRet, forceUpdRet: forceUpdRet, initGameHit: initGameHit,
            unpackAl: unpackAl, forceUpdAl: forceUpdAl
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L87;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain87 = function () {
      var a = globalThis.__L87 || [];
      globalThis.__L87 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT87 ? globalThis.__STAT87() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
