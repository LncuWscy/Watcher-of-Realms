// 阶段46：在 ws2_32 connect 层改写目标（RVA 定位，绕开 getExportByName）
//
// 阶段45 失败原因：Module.getExportByName('ws2_32.dll','connect')
// 报 TypeError: not a function —— 与 ntdll 的情况完全一样。
//
// 解法（阶段23 已验证有效）：从磁盘 PE 解析 RVA，用 base + RVA 定位。
//   ws2_32!connect      RVA 0x11A50
//   ws2_32!WSAConnect   RVA 0x30130
//
// connect(socket s, const sockaddr *name, int namelen)
//   sockaddr_in 布局：+0 family(u16=2) / +2 port(u16 big-endian) / +4 addr(u32 LE) / +8 zero
//
// 策略：
//   * 只改写「目标 = 103.x / 52.x / 54.x / 35.x 等非内网地址」的连接
//   * 保护 127.0.0.1（我方 4000/4015）与 192.168.x（本机网卡）
//   * dry-run 时只观测
(function () {
  function apply(exportsObj) {
    var CONNECT_RVA = 0x11A50;
    var WSACONNECT_RVA = 0x30130;

    function ipToU32(ip) {
      var p = ip.split('.');
      return ((parseInt(p[0], 10)) |
              (parseInt(p[1], 10) << 8) |
              (parseInt(p[2], 10) << 16) |
              (parseInt(p[3], 10) << 24)) >>> 0;
    }

    exportsObj.arm46 = function (targetIp, targetPort, dryRun) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L46 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L46.push(o); return o; };

      var TIP = targetIp || '127.0.0.1';
      var TPORT = parseInt(targetPort || '4106', 10);
      var TARGET_ADDR = ipToU32(TIP);
      var DRY = (dryRun === true || dryRun === 'true' || dryRun === 1);

      var conns = 0, rewritten = 0;
      globalThis.__STAT46 = function () {
        return { conns: conns, rewritten: rewritten, dry: DRY, target: TIP + ':' + TPORT };
      };

      function shouldRewrite(ip) {
        if (ip.indexOf('127.') === 0) return false;      // 保护本机回环
        if (ip.indexOf('192.168.') === 0) return false;  // 保护本机网卡
        if (ip.indexOf('10.') === 0) return false;
        if (ip === '0.0.0.0') return false;
        return true;                                      // 其余（公网）都改
      }

      function hookOne(mod, rva, name) {
        var ptr;
        try {
          ptr = mod.base.add(rva);
          // 简单有效性检查：前几字节不应全 0
          var b = ptr.readByteArray(4);
          var u = new Uint8Array(b);
          if (u[0] === 0 && u[1] === 0) {
            L({ k: 'hook-skip', n: name, reason: 'bytes look empty' });
            return false;
          }
        } catch (e) {
          L({ k: 'hook-fail', n: name, e: '' + e });
          return false;
        }

        try {
          Interceptor.attach(ptr, {
            onEnter: function (args) {
              try {
                var s = args[0].toInt32();
                var namePtr = args[1];
                if (namePtr.isNull()) return;
                var namelen = args[2].toInt32();
                if (namelen < 16) return;

                var family = namePtr.add(0).readU16();
                if (family !== 2) return;               // AF_INET

                var portBE = namePtr.add(2).readU16();
                var port = ((portBE & 0xff) << 8) | ((portBE >> 8) & 0xff);
                var addr = namePtr.add(4).readU32() >>> 0;
                var ip = [addr & 0xff, (addr >>> 8) & 0xff,
                          (addr >>> 16) & 0xff, (addr >>> 24) & 0xff].join('.');

                conns++;
                var rec = { k: 'connect', via: name, n: conns, ip: ip, port: port };
                if (shouldRewrite(ip)) {
                  if (DRY) {
                    rec.action = 'DRY-would-rewrite';
                    rec.newTarget = TIP + ':' + TPORT;
                  } else {
                    namePtr.add(2).writeU16(
                      (((TPORT & 0xff) << 8) | ((TPORT >> 8) & 0xff)) & 0xffff);
                    namePtr.add(4).writeU32(TARGET_ADDR);
                    rewritten++;
                    rec.action = 'REWRITTEN';
                    rec.newTarget = TIP + ':' + TPORT;
                  }
                } else {
                  rec.action = 'protected';
                }
                L(rec);
              } catch (e) {
                L({ k: 'connect-err', e: '' + e });
              }
            }
          });
          L({ k: 'hooked', n: name, at: ptr.toString(), rva: '0x' + rva.toString(16) });
          return true;
        } catch (e) {
          L({ k: 'attach-fail', n: name, e: '' + e });
          return false;
        }
      }

      try {
        var ws2 = null;
        try { ws2 = Process.getModuleByName('ws2_32.dll'); } catch (e) {}
        if (!ws2) {
          out.note = 'ws2_32.dll not loaded';
          return JSON.stringify(out);
        }
        L({ k: 'module', n: 'ws2_32.dll', base: ws2.base.toString() });

        var okCount = 0;
        if (hookOne(ws2, CONNECT_RVA, 'connect')) okCount++;
        if (hookOne(ws2, WSACONNECT_RVA, 'WSAConnect')) okCount++;

        if (okCount === 0) {
          out.note = 'no hook installed';
          out.log = globalThis.__L46;
          return JSON.stringify(out);
        }

        out.ok = true;
        out.note = 'armed46 -> ' + TIP + ':' + TPORT + (DRY ? ' (DRY)' : '') +
                   ' hooks=' + okCount;
        out.log = globalThis.__L46;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L46;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain46 = function () {
      var a = globalThis.__L46 || [];
      globalThis.__L46 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT46 ? globalThis.__STAT46() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
