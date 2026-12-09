// 阶段93：HandleMessage 卡死点精确定位 —— 心跳打点法
//
// probe91 已证：HandleMessage 进入后卡死（hitExit=0, hitRet=0），
// rsi 非 null，msgid=6。probe87 证 0xFD2255（Unpack后）命中。
// 卡点在 0xFD2255 到 0xFD2832（CheckForceUpdate）之间。
//
// 反汇编这段包含 GC write barrier spin lock 和多段字符串处理。
// 本探针在关键跳转点打「心跳序号」（递增序列），最后一个被记录的序号
// 就是执行流卡住前经过的最后一步。
//
// 关键点（按执行顺序）：
//   A  0xFD2255  Unpack 后 test al,al
//   B  0xFD2266  回填 [rsi+0x18] 起点
//   C  0xFD22C9  vResPatch 处理起点（GC屏障后）
//   D  0xFD22E9  vResPatch test eax,eax
//   E  0xFD2349  vResVersion 处理起点
//   F  0xFD2369  vResVersion test eax,eax
//   G  0xFD240B  sApkUpdateAddr 处理起点
//   H  0xFD24E0  sForceVersion 处理起点
//   I  0xFD2576  sClientVersion 处理起点
//   J  0xFD2609  test r14,r14
//   K  0xFD2687  m_ParseExt 后
//   L  0xFD282D  CheckForceUpdate 调用
(function () {
  function apply(exportsObj) {
    exportsObj.arm93 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L93 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L93.push(o); return o; };

      var ga = null;
      var last = 'none';
      var heartbeat = {};

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        var points = [
          [0xFD2255, 'A-UnpackRet'],
          [0xFD2266, 'B-FillBack'],
          [0xFD22C9, 'C-ResPatch'],
          [0xFD22E9, 'D-ResPatchTest'],
          [0xFD2349, 'E-ResVer'],
          [0xFD2369, 'F-ResVerTest'],
          [0xFD240B, 'G-ApkAddr'],
          [0xFD24E0, 'H-ForceVer'],
          [0xFD2576, 'I-ClientVer'],
          [0xFD2609, 'J-TestR14'],
          [0xFD2687, 'K-PostExt'],
          [0xFD282D, 'L-CheckForceUpd']
        ];

        points.forEach(function (pt) {
          var rva = pt[0], name = pt[1];
          try {
            Interceptor.attach(A(rva), {
              onEnter: function () {
                var n = name; // closure
                heartbeat[n] = (heartbeat[n] || 0) + 1;
                last = n;
                if (heartbeat[n] <= 3) L({ k: 'HB', n: n, c: heartbeat[n] });
              }
            });
          } catch (e) { L({ k: 'arm-fail', n: name, e: '' + e }); }
        });
        L({ k: 'arm', n: '心跳打点12点', rva: '0xfd2255..0xfd282d' });

        out.ok = true;
        out.note = 'armed93';
        out.log = globalThis.__L93;
        globalThis.__STAT93 = function () {
          return { last: last, heartbeat: heartbeat };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L93;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain93 = function () {
      var a = globalThis.__L93 || [];
      globalThis.__L93 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT93 ? globalThis.__STAT93() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
