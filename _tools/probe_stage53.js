// 阶段53：精确记录每次 SendData 的 msgid 与时间，弄清 msgid=7 走了几条路径
//
// 阶段52 的困惑：block 触发 patched=1，但服务端仍在 1.937 收到 msgid=7。
// 可能：
//   (a) msgid=7 走了另一个 SendData 地址（不是 0x2172CE0）
//   (b) 泛型共享导致 0x2172CE0 有多个实例，hook 只拦了部分
//   (c) 发送发生在 hook 装好之前（但 hook 1.882 装好，发送 1.937）
//
// 本探针：hook 所有 SendData 泛型实例 + LoginTcpSocket.SendData + MufTcpSocket.SendData，
//   每次记录精确时间戳、msgid、调用者返回地址。
//   不拦截，只观测，先彻底看清事实。
(function () {
  function apply(exportsObj) {
    exportsObj.arm53 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L53 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L53.push(o); return o; };

      var ga = Process.getModuleByName('GameAssembly.dll');
      var A = function (r) { return ga.base.add(r); };
      var tag = function (p) {
        try {
          var m = Process.findModuleByAddress(p);
          if (m === null) return p.toString();
          if (m.name === 'GameAssembly.dll') return 'GA+0x' + p.sub(m.base).toInt32().toString(16);
          return m.name + '+0x' + p.sub(m.base).toInt32().toString(16);
        } catch (e) { return '?'; }
      };

      // 所有 SendData 相关地址（从 script.json 汇总）
      var targets = [
        [0x2172CE0, 'SendData<Auth/GetBulletin/object>'],
        [0x2172470, 'SendData<CheckUpgrade>'],
        [0x2172740, 'SendData<GetZone>'],
        [0x2172A10, 'SendData<UpdateDeviceToken>'],
        [0xFD4D30,  'LoginTcpSocket.SendData'],
        [0x11212D0, 'MufTcpSocket.SendData'],
        [0x2201EF0, 'NetTcpSocket.SendData']
      ];

      try {
        targets.forEach(function (t) {
          try {
            Interceptor.attach(A(t[0]), {
              onEnter: function (args) {
                try {
                  var msgid = args[1].toInt32();   // 泛型 SendData 第二参数是 msgid
                  var rec = {
                    k: 'SEND',
                    fn: t[1],
                    msgid: msgid,
                    ret: tag(this.returnAddress),
                    tms: Date.now() - T0
                  };
                  L(rec);
                } catch (e) { L({ k: 'err', fn: t[1], e: '' + e }); }
              }
            });
            L({ k: 'hooked', n: t[1], rva: '0x' + t[0].toString(16) });
          } catch (e) {
            L({ k: 'hook-fail', n: t[1], e: '' + e });
          }
        });

        out.ok = true;
        out.note = 'armed53';
        out.log = globalThis.__L53;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L53;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain53 = function () {
      var a = globalThis.__L53 || [];
      globalThis.__L53 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
