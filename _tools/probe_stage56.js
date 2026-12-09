// 阶段56：hook InitGameServer 解析 vConnServer 的关键点，确认是否收到正确 ip/port
//
// 目标：确认 CheckUpgrade_SC 的 vConnServer 是否被正确解析，
//       还是解析过程写坏堆。
//
// 关键点（反汇编确认）：
//   0xFD17E5  call 0x289c10  → IndexOf(":")，返回冒号位置到 eax
//   0xFD19E5  call 0x253e4b0  → int.Parse(端口串)
//   0xFD1A00  mov [rdi+0xc8], ebx  → 存 m_iGameServerPort
//   0xFD1AAD  mov rbx, [rdi+0xd0]   → 读 m_sGameServerIP
//
// 本探针：在 0xFD1A00 读 ebx（端口），在 0xFD1AAD 读 [rdi+0xd0]（IP 字符串），
//   确认解析结果是否正确。
(function () {
  function apply(exportsObj) {
    exportsObj.arm56 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L56 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L56.push(o); return o; };

      var readStr = function (p) {
        try {
          if (p.isNull()) return null;
          var len = p.add(0x10).readS32();
          if (len <= 0 || len > 256) return null;
          var buf = p.add(0x14).readByteArray(len * 2);
          var u = new Uint16Array(buf);
          var s = '';
          for (var i = 0; i < len; i++) s += String.fromCharCode(u[i]);
          return s;
        } catch (e) { return null; }
      };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 存端口那一步
        Interceptor.attach(A(0xFD1A00), {
          onEnter: function () {
            try {
              var port = this.context.ebx.toInt32();
              L({ k: 'PORT', port: port });
            } catch (e) { L({ k: 'port-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: '存端口 [rdi+0xc8]', rva: '0xFD1A00' });

        // 读 IP 字符串那一步
        Interceptor.attach(A(0xFD1AAD), {
          onEnter: function () {
            try {
              var ip = this.context.rdi.add(0xd0).readPointer();
              L({ k: 'IP', ip: readStr(ip), ptr: ip.toString() });
            } catch (e) { L({ k: 'ip-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: '读 IP [rdi+0xd0]', rva: '0xFD1AAD' });

        // IndexOf(":") 返回
        Interceptor.attach(A(0xFD17E5), {
          onLeave: function (ret) {
            try {
              L({ k: 'INDEXOF', colon: ret.toInt32() });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'IndexOf 冒号', rva: '0xFD17E5' });

        out.ok = true;
        out.note = 'armed56';
        out.log = globalThis.__L56;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L56;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain56 = function () {
      var a = globalThis.__L56 || [];
      globalThis.__L56 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
