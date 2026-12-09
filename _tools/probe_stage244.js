// 阶段244：LoginTcpSocket 的超时判定
//
// 【铁证（probe242）】
//   WatchDog 关闭的对象 class = LoginTcpSocket
//   LoginTcpSocket : NetTcpSocket，独有字段：
//     +0x100 m_CurrServerIP        string
//     +0x108 m_CurrServerPort      int
//     +0x110 m_ConnectTask         IEnumerator
//     +0x118 m_fConnectTimeOut     float   ★
//     +0x11C m_iCurrConnectTimes   int     ★
//   DomainAndPortTryMaxCount = 3（常量）
//
// WatchDog 在 OnUpdate 里判定「超时/重试次数超限」后 CloseSocket。
//
// 本探针：抓关闭瞬间读 IP/Port/超时/重试次数，并读 SystemData 里
// 与之相关的 m_iLogin_NoNetTimes / m_iLogin_NoConServerTimes。
(function () {
  function apply(exportsObj) {
    exportsObj.arm244 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L244 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L244.push(o); return o;
      };
      var snaps = [];

      function readStr(p) {
        try {
          if (!p || p.isNull()) return null;
          var len = p.add(0x10).readS32();
          if (len <= 0 || len > 256) return 'len=' + len;
          var s = '';
          for (var i = 0; i < len; i++) {
            s += String.fromCharCode(p.add(0x14 + i * 2).readU16());
          }
          return s;
        } catch (e) { return 'ERR'; }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0xFD5728), {
          onEnter: function () {
            var obj = this.context.rdi;
            var o = { k: 'LSOCK', n: snaps.length + 1 };
            try { o.ip = readStr(obj.add(0x100).readPointer()); } catch (e) {}
            try { o.port = obj.add(0x108).readS32(); } catch (e) {}
            try { o.timeout = obj.add(0x118).readFloat(); } catch (e) {}
            try { o.times = obj.add(0x11c).readS32(); } catch (e) {}
            try { o.state = obj.add(0x14).readS32(); } catch (e) {}
            try { o.cFailed = obj.add(0x48).readU8(); } catch (e) {}
            try { o.startT = obj.add(0x40).readS64().toString(); } catch (e) {}
            if (snaps.length < 4) snaps.push(o);
            L(o);
          }
        });
        L({ k: 'arm', n: 'SNAP@0xFD5728' });

        out.ok = true;
        out.note = 'armed244(LoginTcpSocket 超时态)';
        out.log = globalThis.__L244;
        globalThis.__STAT244 = function () { return { snaps: snaps.slice(0, 4) }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L244;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain244 = function () {
      var a = globalThis.__L244 || [];
      globalThis.__L244 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT244 ? globalThis.__STAT244() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
