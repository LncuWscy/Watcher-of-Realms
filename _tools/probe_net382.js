// 阶段382：网络探针（send 上报版）
// 与 dualsrv_spawn.py 的注入机制兼容：on_msg 会把 payload.probe 打到日志。
// 目的：抓 hades 资源下载的真实域名/地址。
(function () {
  var seen = {};

  function report(kind, s) {
    var key = kind + "|" + s;
    if (seen[key]) return;
    seen[key] = 1;
    try { send({ probe: "NET " + kind + " " + s }); } catch (e) { }
  }

  function readCStr(p) {
    try {
      if (!p || p.isNull()) return "?";
      var s = "", i = 0;
      while (i < 200) {
        var b = p.add(i).readU8();
        if (b === 0) break;
        s += String.fromCharCode(b);
        i++;
      }
      return s;
    } catch (e) { return "?"; }
  }

  function readWStr(p) {
    try {
      if (!p || p.isNull()) return "?";
      var s = "", i = 0;
      while (i < 200) {
        var c = p.add(i * 2).readU16();
        if (c === 0) break;
        s += String.fromCharCode(c);
        i++;
      }
      return s;
    } catch (e) { return "?"; }
  }

  function hookExport(modName, fnName, kind, reader) {
    try {
      var m = Process.findModuleByName(modName);
      if (!m) return;
      var addr = m.findExportByName(fnName);
      if (!addr) return;
      Interceptor.attach(addr, {
        onEnter: function (args) {
          try { report(kind, reader(args)); } catch (e) { }
        }
      });
    } catch (e) { }
  }

  hookExport("ws2_32.dll", "getaddrinfo", "DNS", function (a) { return readCStr(a[0]); });
  hookExport("ws2_32.dll", "GetAddrInfoW", "DNSW", function (a) { return readWStr(a[0]); });
  hookExport("ws2_32.dll", "connect", "CONN", function (a) {
    try {
      var sa = a[1];
      var fam = sa.readU16();
      if (fam === 2) {
        var port = (sa.add(2).readU8() << 8) | sa.add(3).readU8();
        var ip = sa.add(4).readU8() + "." + sa.add(5).readU8() + "." +
                 sa.add(6).readU8() + "." + sa.add(7).readU8();
        return ip + ":" + port;
      }
      return "fam=" + fam;
    } catch (e) { return "?"; }
  });
  hookExport("winhttp.dll", "WinHttpConnect", "WINHTTP", function (a) { return readWStr(a[1]); });
  hookExport("wininet.dll", "InternetConnectW", "WININET", function (a) { return readWStr(a[1]); });
  hookExport("wininet.dll", "InternetConnectA", "WININET", function (a) { return readCStr(a[1]); });
})();
