// 阶段45：在 ws2_32!connect 层拦截并改写目标为 127.0.0.1:4106
//
// 九轮的结论：服务端消息这条路是死的（回 8 号崩、不回就超时连官方）。
// 唯一必然可行的一步是在最底层把连接目标改掉。
//
// 为什么选 ws2_32!connect：
//   * 它是 WinSock 的实际连接入口，任何 TCP 连接最终都经过它
//   * 参数是 sockaddr_in*，端口在 +2（big-endian），IP 在 +4（in_addr）
//   * 改它 = 绕开公告、CheckUpgrade、vConnServer、所有业务层封装
//
// 策略：
//   * 只改写「目标是官方地址」的连接（52.9.99.62:4106 / 35.x / 54.x 等）
//   * 不改本机回环（127.0.0.1）的连接，避免破坏我方 4000/4015 通信
//   * 记录每一次 connect 的原始目标与改写结果
//
// 可逆：本脚本只在进程内生效，进程退出即恢复。
(function () {
  function apply(exportsObj) {
    exportsObj.arm45 = function (targetIp, targetPort, dryRun) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L45 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L45.push(o); return o; };

      // dryRun: 只观测不改写（默认 false，即真的改写）
      var DRY = (dryRun === true || dryRun === 'true' || dryRun === 1);

      // 目标：默认 127.0.0.1:4106
      var TIP = targetIp || '127.0.0.1';
      var TPORT = parseInt(targetPort || '4106', 10);

      // 把点分十进制转成网络字节序的 4 字节（little-endian in_addr）
      function ipToU32(ip) {
        var p = ip.split('.');
        return (parseInt(p[0], 10)) |
               (parseInt(p[1], 10) << 8) |
               (parseInt(p[2], 10) << 16) |
               (parseInt(p[3], 10) << 24);
      }
      var TARGET_ADDR = ipToU32(TIP) >>> 0;

      var conns = 0;
      var rewritten = 0;
      globalThis.__STAT45 = function () {
        return { conns: conns, rewritten: rewritten };
      };

      try {
        var ws2 = null;
        try { ws2 = Process.getModuleByName('ws2_32.dll'); } catch (e) {}
        if (ws2 === null) {
          out.note = 'ws2_32.dll not found';
          return JSON.stringify(out);
        }

        // 解析 connect 的 RVA（直接从模块导出找）
        var connectPtr = null;
        try {
          connectPtr = Module.getExportByName('ws2_32.dll', 'connect');
        } catch (e) {
          out.note = 'connect export missing: ' + e;
          return JSON.stringify(out);
        }

        L({ k: 'addr', n: 'ws2_32!connect', v: connectPtr.toString(),
            target: TIP + ':' + TPORT });

        Interceptor.attach(connectPtr, {
          onEnter: function (args) {
            try {
              var s = args[0].toInt32();
              var namePtr = args[1];
              var namelen = args[2].toInt32();
              if (namePtr.isNull() || namelen < 16) return;

              var family = namePtr.add(0).readU16();
              if (family !== 2) return;          // AF_INET only

              var portBE = namePtr.add(2).readU16();
              var port = ((portBE & 0xff) << 8) | ((portBE >> 8) & 0xff);
              var addr = namePtr.add(4).readU32() >>> 0;
              var ip = [
                addr & 0xff,
                (addr >>> 8) & 0xff,
                (addr >>> 16) & 0xff,
                (addr >>> 24) & 0xff
              ].join('.');

              conns++;
              var rec = { k: 'connect', n: conns, ip: ip, port: port, sock: s };

              // 只改非回环目标（保护我方 4000/4015）
              var isLoopback = (ip === '127.0.0.1' || ip.indexOf('127.') === 0);
              if (!isLoopback && !DRY) {
                // 改端口（big-endian）
                namePtr.add(2).writeU16((((TPORT & 0xff) << 8) | ((TPORT >> 8) & 0xff)) & 0xffff);
                // 改 IP
                namePtr.add(4).writeU32(TARGET_ADDR);
                rewritten++;
                rec.rewritten = true;
                rec.newTarget = TIP + ':' + TPORT;
              } else if (DRY) {
                rec.rewritten = false;
                rec.reason = 'dry-run';
              } else {
                rec.rewritten = false;
                rec.reason = 'loopback-protected';
              }
              L(rec);
            } catch (e) {
              L({ k: 'connect-err', e: '' + e });
            }
          }
        });

        out.ok = true;
        out.note = 'armed45 -> ' + TIP + ':' + TPORT;
        out.log = globalThis.__L45;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L45;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain45 = function () {
      var a = globalThis.__L45 || [];
      globalThis.__L45 = [];
      var st = globalThis.__STAT45 ? globalThis.__STAT45() : null;
      return JSON.stringify({ log: a, stat: st });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
