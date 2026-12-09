// 阶段47：找出客户端拿到官方地址的真实路径
//
// 阶段46 已确认真实网络路径：
//   127.0.0.1:7897   → Clash 代理（verge-mihomo）
//   127.0.0.1:54020  → 我方 4000
//   127.0.0.1:54022  → 我方 4015
//
// 也就是说：客户端把官方流量交给代理，所以在 ws2_32!connect 层
// 看到的目标永远是 127.0.0.1:7897，看不到真实官方 IP。
// 直接改 connect 目标会连累所有出网（包括代理本身）。
//
// 所以要往上游找：客户端是**怎么拿到官方地址的**。
//   A) 硬编码 IP 字符串 → 经 inet_addr / inet_pton 转成二进制
//   B) 域名 → 经 getaddrinfo / gethostbyname 解析
//   C) 用 .NET 的 Dns / IPAddress.Parse（IL2CPP 实现，不走 ws2_32）
//
// 本探针同时挂这几个点，看哪个被调用、参数是什么。只读。
(function () {
  function apply(exportsObj) {
    var RVA = {
      connect:      0x11A50,
      WSAConnect:   0x30130,
      inet_addr:    0x12670,
      inet_pton:    0x21970,
      getaddrinfo:  0x3710,
      GetAddrInfoW: 0x5B20,
      gethostbyname: 0x266D0,
      WSAStringToAddressA: 0x12D20
    };

    exportsObj.arm47 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L47 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L47.push(o); return o; };

      var readCStr = function (p, max) {
        try {
          if (p.isNull()) return null;
          var n = max || 128;
          var b = new Uint8Array(p.readByteArray(n));
          var s = '';
          for (var i = 0; i < b.length; i++) {
            if (b[i] === 0) break;
            s += String.fromCharCode(b[i]);
          }
          return s;
        } catch (e) { return null; }
      };

      var readWStr = function (p, max) {
        try {
          if (p.isNull()) return null;
          var n = max || 128;
          var b = new Uint8Array(p.readByteArray(n * 2));
          var s = '';
          for (var i = 0; i < n; i++) {
            var c = b[i * 2] | (b[i * 2 + 1] << 8);
            if (c === 0) break;
            s += String.fromCharCode(c);
          }
          return s;
        } catch (e) { return null; }
      };

      try {
        var ws2 = Process.getModuleByName('ws2_32.dll');
        L({ k: 'module', base: ws2.base.toString() });

        function hook(name, handler) {
          var rva = RVA[name];
          if (rva === undefined) return;
          try {
            var ptr = ws2.base.add(rva);
            Interceptor.attach(ptr, handler);
            L({ k: 'hooked', n: name, rva: '0x' + rva.toString(16) });
          } catch (e) {
            L({ k: 'hook-fail', n: name, e: '' + e });
          }
        }

        // inet_addr(const char* cp)  → rcx
        hook('inet_addr', {
          onEnter: function (args) {
            try {
              var s = readCStr(args[0], 64);
              L({ k: 'inet_addr', s: s });
            } catch (e) {}
          }
        });

        // inet_pton(int af, const char* src, void* dst) → ecx, rdx, r8
        hook('inet_pton', {
          onEnter: function (args) {
            try {
              var af = args[0].toInt32();
              var s = readCStr(args[1], 64);
              L({ k: 'inet_pton', af: af, s: s });
            } catch (e) {}
          }
        });

        // getaddrinfo(const char* node, const char* service, ...) → rcx, rdx
        hook('getaddrinfo', {
          onEnter: function (args) {
            try {
              var node = readCStr(args[0], 256);
              var svc = readCStr(args[1], 32);
              L({ k: 'getaddrinfo', node: node, service: svc });
            } catch (e) {}
          }
        });

        // GetAddrInfoW(PCWSTR node, PCWSTR service, ...)
        hook('GetAddrInfoW', {
          onEnter: function (args) {
            try {
              var node = readWStr(args[0], 256);
              var svc = readWStr(args[1], 32);
              L({ k: 'GetAddrInfoW', node: node, service: svc });
            } catch (e) {}
          }
        });

        // gethostbyname(const char* name)
        hook('gethostbyname', {
          onEnter: function (args) {
            try {
              L({ k: 'gethostbyname', name: readCStr(args[0], 256) });
            } catch (e) {}
          }
        });

        // WSAStringToAddressA(LPSTR AddressString, INT AddressFamily, ...)
        hook('WSAStringToAddressA', {
          onEnter: function (args) {
            try {
              L({ k: 'WSAStringToAddressA', s: readCStr(args[0], 64),
                  af: args[1].toInt32() });
            } catch (e) {}
          }
        });

        // connect 只统计，不改
        hook('connect', {
          onEnter: function (args) {
            try {
              var np = args[1];
              if (np.isNull() || args[2].toInt32() < 16) return;
              if (np.add(0).readU16() !== 2) return;
              var pb = np.add(2).readU16();
              var port = ((pb & 0xff) << 8) | ((pb >> 8) & 0xff);
              var a = np.add(4).readU32() >>> 0;
              var ip = [a & 0xff, (a >>> 8) & 0xff, (a >>> 16) & 0xff,
                        (a >>> 24) & 0xff].join('.');
              L({ k: 'connect', ip: ip, port: port });
            } catch (e) {}
          }
        });

        out.ok = true;
        out.note = 'armed47';
        out.log = globalThis.__L47;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L47;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain47 = function () {
      var a = globalThis.__L47 || [];
      globalThis.__L47 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
