// 阶段21：确认 InitGameServer 收到的 r12 究竟来自哪个来源。
//
// 关键事实（阶段14 实测）：
//   即使把 WOR_GAME_HOST/PORT 设成 9.9.9.9:8888，客户端仍然
//   SET-PORT=4106 且连 52.9.99.62:4106。
//   而 4106 恰是我上一轮用过的端口 —— 说明那只是巧合，不是我方数据生效。
//
// 唯一调用点 0xFD2A60（在 CheckUpgrade handler 内）：
//   0xFD2A56  mov rdx,[rbp+0xB8]   ; ref Cmd_Login_CheckUpgrade_SC ack
//   0xFD2A5D  mov rcx,r15
//   0xFD2A60  call InitGameServer
//
// 所以：如果客户端根本不走 Handler_Login_CheckUpgrade_SC（即没有真的收到
// CheckUpgrade_SC），那么 InitGameServer 不可能由 0xFD2A60 调用 ——
// 但实测它确实被调用了。这意味着存在**第二个调用路径**，而静态扫描
// 只找到一处（因为其余是虚表/委托调用）。
//
// 本探针：在 InitGameServer 入口直接检查 rdx 指向的对象，
// 读它的 +0x48（vConnServer）列表内容，并与我方发出的字节对照。
(function () {
  function apply(exportsObj) {
    exportsObj.arm21 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L21 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L21.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0xFD16E0), {
          onEnter: function (args) {
            var ack = args[1];          // rdx = Cmd_Login_CheckUpgrade_SC
            var ra = 0;
            try { ra = this.returnAddress.sub(ga.base).toInt32(); } catch (e) {}
            L({ k: 'InitGameServer', caller: 'GA+0x' + ra.toString(16),
                ack: ack.toString() });
            if (ack.isNull()) { L({ k: 'ack-null' }); return; }

            // iZoneId(0x10) / sClientVersion(0x18) / vConnServer(0x48) / iRetryNum(0x58)
            try {
              L({ k: 'zoneId', v: ack.add(0x10).readU32() });
            } catch (e) {}
            try {
              L({ k: 'retryNum', v: ack.add(0x58).readU32() });
            } catch (e) {}

            // 读 StringWrapper(0x18): value@0, valueBytes@8
            try {
              var sv = ack.add(0x18).readPointer();
              if (!sv.isNull()) {
                var vb = ack.add(0x20).readPointer();
                var s = '';
                if (!vb.isNull()) {
                  var n = vb.add(0x18).readU32();
                  if (n > 0 && n < 64) {
                    s = String.fromCharCode.apply(null,
                      new Uint8Array(vb.add(0x20).readByteArray(n)));
                  }
                }
                L({ k: 'clientVersion', v: s });
              }
            } catch (e) { L({ k: 'cv-err', e: '' + e }); }

            // vConnServer = XList<StringWrapper> @0x48
            // XList 布局（实测）：+0x00 数组对象指针 / +0x08 count
            // 数组对象是托管 byte[]/object[]，元素从 +0x20 开始
            // 但 count=1 时元素读成 null，说明 +0x08 不是 count，
            // 或者元素不是 8 字节引用。这里把整块内存 dump 出来自己看。
            try {
              var lst = ack.add(0x48);
              var raw0 = lst.readPointer();
              L({ k: 'vcs-at48', p0: raw0.toString(),
                  u32_0: lst.add(0x0).readU32(),
                  u32_4: lst.add(0x4).readU32(),
                  u32_8: lst.add(0x8).readU32(),
                  p10: lst.add(0x10).readPointer().toString(),
                  u32_18: lst.add(0x18).readU32() });
              // 若 +0x00 是数组对象，dump 它前 0x60 字节
              if (!raw0.isNull()) {
                L({ k: 'arr-dump', hex: hexdump ? '' : '' });
                try {
                  var buf = raw0.readByteArray(0x60);
                  var b = new Uint8Array(buf), hx = '';
                  for (var k2 = 0; k2 < b.length; k2++) {
                    hx += ('0' + b[k2].toString(16)).slice(-2) + (k2 % 16 === 15 ? ' | ' : ' ');
                  }
                  L({ k: 'arr-hex', hex: hx });
                } catch (e) { L({ k: 'arr-err', e: '' + e }); }
              }
            } catch (e) { L({ k: 'vcs-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'InitGameServer', rva: '0xFD16E0' });

        out.ok = true;
        out.note = 'armed21';
        out.log = globalThis.__L21;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L21;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain21 = function () {
      var a = globalThis.__L21 || [];
      globalThis.__L21 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
