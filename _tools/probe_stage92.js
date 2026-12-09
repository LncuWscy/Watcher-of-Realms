// 阶段92：定位 HandleMessage 卡死的字段处理函数
//
// probe91 证明：HandleMessage 进入后既异常退出(0xFD32B2)也不正常返回(0xFD3282)，
// rsi 非 null，msgid=6。说明卡在某个字段处理函数内部。
//
// 反汇编 HandleMessage 字段处理链：
//   FD2266 回填 [rsi+0x18]=CheckUpgrade_SC
//   FD22DD [rcx+0x28]=vResPatch → SetResPatch(0x1184F00)
//   FD235D [rcx+0x38]=vResVersion → SetResVersion(0x11851B0)
//   FD2440 sApkUpdateAddr → 0x30A8430
//   FD2560 sForceVersion → 0x30A8430
//   FD25F3 sClientVersion → 0x30A8430
//   FD282D CheckForceUpdate(0xFD1320)
//   FD2A60 InitGameServer(0xFD16E0)
//
// 本探针 hook 每个字段处理函数的入口 + onLeave，确认哪个没返回。
(function () {
  function apply(exportsObj) {
    exportsObj.arm92 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L92 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L92.push(o); return o; };

      var ga = null;
      var cnt = {};

      function watch(rva, name) {
        cnt[name] = cnt[name] || { enter: 0, leave: 0 };
        try {
          Interceptor.attach(ga.base.add(rva), {
            onEnter: function () {
              cnt[name].enter++;
              if (cnt[name].enter <= 5) L({ k: 'ENTER', n: name, c: cnt[name].enter });
            },
            onLeave: function () {
              cnt[name].leave++;
              if (cnt[name].leave <= 5) L({ k: 'LEAVE', n: name, c: cnt[name].leave });
            }
          });
          L({ k: 'arm', n: name, rva: '0x' + rva.toString(16) });
        } catch (e) { L({ k: 'arm-fail', n: name, e: '' + e }); }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        watch(0x1184F00, 'SetResPatch');
        watch(0x11851B0, 'SetResVersion');
        watch(0x1185460, 'SetBaseCdnPath');
        watch(0xFD1320, 'CheckForceUpdate');
        watch(0xFD16E0, 'InitGameServer');

        out.ok = true;
        out.note = 'armed92';
        out.log = globalThis.__L92;
        globalThis.__STAT92 = function () {
          var s = {};
          for (var k in cnt) s[k] = cnt[k];
          return s;
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L92;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain92 = function () {
      var a = globalThis.__L92 || [];
      globalThis.__L92 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT92 ? globalThis.__STAT92() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
