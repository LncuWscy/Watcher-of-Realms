// 阶段211：Exchange_SessionKey_SC 为什么没被接受
//
// 【当前循环】
//   raw/snd 序列 = [10001, 10101, 10007] × 4（完全一致，没有丢包）
//   服务端每次都正确回了 10002 / 10102 / 10008
//   但客户端仍然每 6 秒重来一遍，Player.log: "SendGameMessage 10007 was blocked!"
//
// 说明 10008（Exchange_SessionKey_SC，25B）的内容不被接受，
// 客户端因此认为密钥交换没完成，再次发起。
//
// 【SC 结构（dump.cs）】
//   Cmd_Net_Exchange_SessionKey_SC { StringWrapper sNewSessionKey }  ← 只有 1 个字段
//   Pack RVA 0x2E545D0 / Unpack RVA 0x2E54740
//
// 本探针：
//   ① 在 Unpack 后读客户端拿到的 sNewSessionKey（确认是否非空、内容是什么）
//   ② 挂 Handler_Net_Exchange_SessionKey_SC.HandleMessage（0x11D9A50）看是否被调用
(function () {
  function apply(exportsObj) {
    exportsObj.arm211 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L211 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L211.push(o); return o;
      };
      var c = { unp: 0, hnd: 0 };

      function readIl2cppStr(p) {
        try {
          if (!p || p.isNull()) return null;
          var len = p.add(0x10).readS32();
          if (len <= 0 || len > 2048) return 'len=' + len;
          var s = '';
          for (var i = 0; i < len; i++) {
            s += String.fromCharCode(p.add(0x14 + i * 2).readU16());
          }
          return s;
        } catch (e) {
          return 'ERR ' + e;
        }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① Unpack 之后读结果
        try {
          Interceptor.attach(A(0x2E54740), {
            onEnter: function () { c.unp++; },
            onLeave: function () {
              if (c.unp <= 6) L({ k: 'UNPACK-SC', n: c.unp, note: 'done' });
            }
          });
          L({ k: 'arm', n: 'UNPACK@0x2E54740 (Exchange_SessionKey_SC)' });
        } catch (e) { L({ k: 'arm-fail', n: 'unp', e: '' + e }); }

        // ② handler
        try {
          Interceptor.attach(A(0x11D9A50), {
            onEnter: function () {
              c.hnd++;
              var key = '?';
              try {
                var p = this.context.rdx;
                if (p && !p.isNull()) {
                  // ReturnMsg 的 bt 字段（SDP 字节）在 +0x28 附近
                  var ptr = p.add(0x28).readPointer();
                  key = readIl2cppStr(ptr);
                }
              } catch (e) { key = 'ERR ' + e; }
              if (c.hnd <= 6) L({ k: 'HANDLER-EXKEY', n: c.hnd, key: key });
            }
          });
          L({ k: 'arm', n: 'HND@0x11D9A50' });
        } catch (e) { L({ k: 'arm-fail', n: 'hnd', e: '' + e }); }

        out.ok = true;
        out.note = 'armed211(Exchange_SC 接受判定)';
        out.log = globalThis.__L211;
        globalThis.__STAT211 = function () {
          return { unp: c.unp, hnd: c.hnd };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L211;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain211 = function () {
      var a = globalThis.__L211 || [];
      globalThis.__L211 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT211 ? globalThis.__STAT211() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
