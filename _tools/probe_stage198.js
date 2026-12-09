// 阶段198：确认 vBattleProxy 是否真的填进了 m_lGameServerProxyIP
//
// 【已定位的完整机制】
//   InitGameServer(0xFD16E0) 里：
//     0xFD1C10  call 0x30A1D50      String.Split(分隔符, 2 段上限, ...)
//     0xFD1C21  cmp [rax+0x18], 2   ★ 分割结果必须恰好 2 段
//     0xFD1C25  jne 0xfd1b50        否则跳过（不填代理列表）
//     0xFD1C2B  mov rsi,[rax+0x28]  取第 2 段（端口字符串）
//     0xFD1C52  call 0x253E4B0      Convert.ToInt32 -> 端口
//     0xFD1C6A  mov rcx,[rdi+0xD0]  m_lGameServerProxyIP
//     0xFD1C8F  call 0x3BF9ED0      List<string>.Add(IP)
//     0xFD1C94  mov rcx,[rdi+0xD8]  m_lGameServerProxyPort
//     0xFD1CA6  call 0x250AA0       List<int>.Add(port)
//
// 服务端 vBattleProxy 当前是 ["127.0.0.1:9110"]（1 项）。
// 若客户端对它做 Split(':') 得到 ["127.0.0.1","9110"] 共 2 段 → 应能填上。
//
// 本探针在 0xFD1C6A / 0xFD1C94 各挂一点，直接看写入前后的长度。
// 同时打印 0xFD1C21 的分段数，判断到底卡在哪个条件。
(function () {
  function apply(exportsObj) {
    exportsObj.arm198 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L198 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L198.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var c = { seg: 0, addIP: 0, addPort: 0 };
      var segs = [];

      var i32 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readS32(); } catch (e) {}
        return -999999;
      };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① 分段数检查
        try {
          Interceptor.attach(A(0xFD1C21), {
            onEnter: function () {
              c.seg++;
              var n = -1;
              try { n = this.context.rax.add(0x18).readS32(); } catch (e) {}
              if (segs.length < 8) segs.push(n);
              if (c.seg <= 6) L({ k: 'SPLIT', n: c.seg, segments: n, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'SPLIT@0xFD1C21' });
        } catch (e) { L({ k: 'arm-fail', n: 'split', e: '' + e }); }

        // ② 写 IP 列表前
        try {
          Interceptor.attach(A(0xFD1C6A), {
            onEnter: function () {
              c.addIP++;
              var info = this.context.rdi;
              var lst = null, len = -1;
              try { lst = info.add(0xd0).readPointer(); } catch (e) {}
              len = i32(lst, 0x18);
              if (c.addIP <= 6) L({ k: 'BEFORE-ADD-IP', n: c.addIP, listLen: len, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'ADD-IP@0xFD1C6A' });
        } catch (e) { L({ k: 'arm-fail', n: 'addip', e: '' + e }); }

        // ③ 写 Port 列表前
        try {
          Interceptor.attach(A(0xFD1C94), {
            onEnter: function () {
              c.addPort++;
              var info = this.context.rdi;
              var lst = null, len = -1;
              try { lst = info.add(0xd8).readPointer(); } catch (e) {}
              len = i32(lst, 0x18);
              if (c.addPort <= 6) L({ k: 'BEFORE-ADD-PORT', n: c.addPort, listLen: len, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'ADD-PORT@0xFD1C94' });
        } catch (e) { L({ k: 'arm-fail', n: 'addport', e: '' + e }); }

        out.ok = true;
        out.note = 'armed198(代理列表填充链)';
        out.log = globalThis.__L198;
        globalThis.__STAT198 = function () {
          return { seg: c.seg, addIP: c.addIP, addPort: c.addPort, segments: segs.slice(0, 8) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L198;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain198 = function () {
      var a = globalThis.__L198 || [];
      globalThis.__L198 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT198 ? globalThis.__STAT198() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
