// 阶段48：按端口把官方连接重定向到 127.0.0.1（真正的接管）
//
// 阶段47 的重大发现（p65_reply5.log）：
//   我方只回 Auth 后，客户端 10 秒超时回落官方，完整路径第一次暴露：
//     11.705  getaddrinfo node="login.ztdheros.com"  → 54.153.7.230:4000
//     13.790  connect ip="52.9.99.62" port=4106      → 官方游戏服
//     2.091   connect ip="35.172.85.176" port=9110   → 官方上报服
//
// 这解释了阶段23/25 所有「存活」假象：客户端超时后连官方跑起来了。
//
// 本探针做真正的接管：在 ws2_32!connect 层，把「公网地址 + 特定端口」
// 改写成 127.0.0.1 + 同一端口。不依赖 vConnServer、不依赖任何消息成功送达。
//
// 端口映射（可配）：
//   4000  → 127.0.0.1:4000   登录服（已实现）
//   4015  → 127.0.0.1:4015   上报服（已实现）
//   4106  → 127.0.0.1:4106   游戏服（已实现，这是关键）
//   9110  → 127.0.0.1:4015   官方上报服 → 我方上报
//
// 保护：127.x / 192.168.x / 10.x 一律不动，避免破坏我方已有连接与本地代理。
(function () {
  function apply(exportsObj) {
    var CONNECT_RVA = 0x11A50;
    var WSACONNECT_RVA = 0x30130;

    // 端口 -> 目标 IP（默认全指本机）
    var PORT_MAP = null;

    function ipToU32(ip) {
      var p = ip.split('.');
      return ((parseInt(p[0], 10)) |
              (parseInt(p[1], 10) << 8) |
              (parseInt(p[2], 10) << 16) |
              (parseInt(p[3], 10) << 24)) >>> 0;
    }

    exportsObj.arm48 = function (mapJson, dryRun) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L48 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L48.push(o); return o; };

      var DRY = (dryRun === true || dryRun === 'true' || dryRun === 1);

      // 默认映射：只重定向登录/上报/游戏服，9110 上报服保持官方（无害，避免干扰）
      PORT_MAP = {
        4000: '127.0.0.1',
        4015: '127.0.0.1',
        4106: '127.0.0.1'
      };

      // 允许覆盖：{"4106":"127.0.0.1","9110":"127.0.0.1"}
      if (mapJson) {
        try {
          var m = (typeof mapJson === 'string') ? JSON.parse(mapJson) : mapJson;
          for (var k in m) PORT_MAP[parseInt(k, 10)] = m[k];
        } catch (e) {
          L({ k: 'map-parse-err', e: '' + e });
        }
      }

      var stats = { seen: 0, rewritten: 0, byPort: {} };
      globalThis.__STAT48 = function () { return stats; };

      function isPrivate(ip) {
        if (ip.indexOf('127.') === 0) return true;
        if (ip.indexOf('192.168.') === 0) return true;
        if (ip.indexOf('10.') === 0) return true;
        if (ip.indexOf('172.16.') === 0) return true;
        if (ip === '0.0.0.0') return true;
        if (ip === '255.255.255.255') return true;
        return false;
      }

      function makeHandler(name) {
        return {
          onEnter: function (args) {
            try {
              var namePtr = args[1];
              if (namePtr.isNull()) return;
              var namelen = args[2].toInt32();
              if (namelen < 16) return;
              if (namePtr.add(0).readU16() !== 2) return;   // AF_INET

              var portBE = namePtr.add(2).readU16();
              var port = ((portBE & 0xff) << 8) | ((portBE >> 8) & 0xff);
              var addr = namePtr.add(4).readU32() >>> 0;
              var ip = [addr & 0xff, (addr >>> 8) & 0xff,
                        (addr >>> 16) & 0xff, (addr >>> 24) & 0xff].join('.');

              stats.seen++;
              var rec = { k: 'connect', via: name, ip: ip, port: port };

              if (isPrivate(ip)) {
                rec.action = 'private-skip';
                // 只记录 4106 相关的，避免刷屏
                if (port === 4106 || port === 4000 || port === 4015) L(rec);
                return;
              }

              var destIp = PORT_MAP[port];
              if (!destIp) {
                rec.action = 'no-map';
                L(rec);
                return;
              }

              if (DRY) {
                rec.action = 'DRY';
                rec.newTarget = destIp + ':' + port;
                L(rec);
                return;
              }

              // 真正改写
              namePtr.add(4).writeU32(ipToU32(destIp));
              // 端口不变（同端口映射）；若需改端口，在此处一并写
              stats.rewritten++;
              stats.byPort[port] = (stats.byPort[port] || 0) + 1;
              rec.action = 'REWRITTEN';
              rec.newTarget = destIp + ':' + port;
              L(rec);
            } catch (e) {
              L({ k: 'connect-err', e: '' + e });
            }
          }
        };
      }

      try {
        var ws2 = Process.getModuleByName('ws2_32.dll');
        L({ k: 'module', base: ws2.base.toString() });

        var installed = 0;
        try {
          Interceptor.attach(ws2.base.add(CONNECT_RVA), makeHandler('connect'));
          installed++;
          L({ k: 'hooked', n: 'connect', rva: '0x' + CONNECT_RVA.toString(16) });
        } catch (e) {
          L({ k: 'hook-fail', n: 'connect', e: '' + e });
        }
        try {
          Interceptor.attach(ws2.base.add(WSACONNECT_RVA), makeHandler('WSAConnect'));
          installed++;
          L({ k: 'hooked', n: 'WSAConnect', rva: '0x' + WSACONNECT_RVA.toString(16) });
        } catch (e) {
          L({ k: 'hook-fail', n: 'WSAConnect', e: '' + e });
        }

        if (!installed) {
          out.note = 'no hook';
          out.log = globalThis.__L48;
          return JSON.stringify(out);
        }

        L({ k: 'port-map', map: PORT_MAP, dry: DRY });
        out.ok = true;
        out.note = 'armed48 hooks=' + installed + (DRY ? ' DRY' : '');
        out.log = globalThis.__L48;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L48;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain48 = function () {
      var a = globalThis.__L48 || [];
      globalThis.__L48 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT48 ? globalThis.__STAT48() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
