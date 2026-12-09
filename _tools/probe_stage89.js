// 阶段89：观测 GameServerConfig 生命周期 —— 定位 Init 为何未被调用
//
// GameServerConfig 关键方法（dump.cs）：
//   .ctor          0x11D7BD0
//   get_Instance   0x2ED9CB0（泛型共享 Singleton<T>.get_Instance）
//   Init           0x11D4D00  ← probe88 已证零命中
//   ParseServerVer  0x11D6090
//   ParseIPList     0x11D6EF0
//   ParseVersionInfo 0x11D5F40
//   ParseRealVerInfo 0x11D4F50
//
// 本探针 hook 构造、Init、Parse* 系列，确认启动流程走到哪一步。
(function () {
  function apply(exportsObj) {
    exportsObj.arm89 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L89 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L89.push(o); return o; };

      var ga = null;
      var cnt = { ctor: 0, init: 0, parseServerVer: 0, parseIPList: 0, parseVersionInfo: 0, parseRealVerInfo: 0 };

      function watch(rva, name, key) {
        try {
          Interceptor.attach(ga.base.add(rva), {
            onEnter: function () {
              cnt[key]++;
              if (cnt[key] <= 5) L({ k: name, n: cnt[key] });
            }
          });
          L({ k: 'arm', n: name, rva: '0x' + rva.toString(16) });
        } catch (e) { L({ k: 'arm-fail', n: name, e: '' + e }); }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        watch(0x11D7BD0, 'GameServerConfig.ctor', 'ctor');
        watch(0x11D4D00, 'GameServerConfig.Init', 'init');
        watch(0x11D6090, 'ParseServerVer', 'parseServerVer');
        watch(0x11D6EF0, 'ParseIPList', 'parseIPList');
        watch(0x11D5F40, 'ParseVersionInfo', 'parseVersionInfo');
        watch(0x11D4F50, 'ParseRealVerInfo', 'parseRealVerInfo');

        out.ok = true;
        out.note = 'armed89';
        out.log = globalThis.__L89;
        globalThis.__STAT89 = function () { return cnt; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L89;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain89 = function () {
      var a = globalThis.__L89 || [];
      globalThis.__L89 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT89 ? globalThis.__STAT89() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
