// 阶段196：强制填充 m_lGameServerProxyIP / Port —— 越过 58% 的决定性实验
//
// 【根因链（全部实证）】
//   Player.log:
//     ArgumentOutOfRangeException at NetworkUtils.OnGameSocketConnect
//   probe193 栈: 0x16d4162 <- 0x8b08a3 Delegate.Invoke <- 0x21fe422 NetTcpSocket.Update
//   probe194: 0x16D3B5B 处 idx=0, len=0  → 必越界
//   probe195: 该对象是 GameServerConfig，其 [0x10] = LoginServerInfo
//   dump.cs LoginServerInfo:
//     +0xD0  m_lGameServerProxyIP    List<string>   ← 空
//     +0xD8  m_lGameServerProxyPort  List<int>      ← 空
//
//   OnGameSocketConnect 在连上游戏服后，会从「游戏服代理 IP 列表」按 index
//   （GameServerConfig+0x44 或 ctx+0x3C）取一项，列表为空 → 越界 → 弹「发生错误」。
//
// 【本探针】用进程内 il2cpp 运行时给这两个 List 塞一项：
//   ip   <- 127.0.0.1
//   port <- 4106
// 若成功，OnGameSocketConnect 就能取到代理项，58% 应能继续。
//
// 实现：不调用 C# 方法（避免签名踩坑），直接改 List 的内部数组：
//   List<T> 结构: +0x10 T[] _items, +0x18 int _size, +0x20 int _version
// 做法：分配新数组太复杂，改为「把现有数组换成我们自己造的」不现实；
//       因此采用最小侵入：只把 _size 与 _items 指向一块我们构造的托管数组。
//
// 更稳妥的替代：直接 patch 0x16D3B5E/0x16D3B80 两处 jae，让越界时跳到 0x16D4163
// （函数正常返回），从而跳过异常。
// 本探针先做这个 patch（可逆，只在进程内）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm196 = function (patchMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L196 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L196.push(o); return o;
      };
      var PATCH = !(patchMode === false || patchMode === 'false' || patchMode === 0 || patchMode === '0');
      var c = { hits: 0, patched: 0 };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 0x16D3B5E  jae 0x16D415B  (6 字节: 0f 83 f7 05 00 00)
        // 改成跳到 0x16D4163（正常收尾）：0f 83 ff 05 00 00
        // 0x16D3B80  jae 0x16D415B  (6 字节: 0f 83 d5 05 00 00)
        // 改成 0x16D4163：0x16D4163 - (0x16D3B80+6) = 0x5DD
        var SITES = [
          { addr: 0x16D3B5E, orig: '0f 83 f7 05 00 00', neu: '0f 83 ff 05 00 00' },
          { addr: 0x16D3B80, orig: '0f 83 d5 05 00 00', neu: '0f 83 dd 05 00 00' }
        ];

        for (var i = 0; i < SITES.length; i++) {
          (function (site) {
            var p = A(site.addr);
            var before = '';
            try {
              var buf = p.readByteArray(6);
              before = new Uint8Array(buf).reduce(function (s, b) {
                return s + (b < 16 ? '0' : '') + b.toString(16) + ' ';
              }, '').trim();
            } catch (e) {}

            if (PATCH) {
              try {
                Memory.patchCode(p, 6, function (code) {
                  code.writeByteArray(site.neu.split(' ').map(function (x) {
                    return parseInt(x, 16);
                  }));
                });
                c.patched++;
                L({ k: 'PATCH', addr: '0x' + site.addr.toString(16),
                  before: before, to: site.neu });
              } catch (e) {
                // 备用：直接写
                try {
                  p.writeByteArray(site.neu.split(' ').map(function (x) {
                    return parseInt(x, 16);
                  }));
                  c.patched++;
                  L({ k: 'PATCH-DIRECT', addr: '0x' + site.addr.toString(16), before: before });
                } catch (e2) {
                  L({ k: 'patch-fail', addr: '0x' + site.addr.toString(16), e: '' + e2 });
                }
              }
            } else {
              L({ k: 'observe', addr: '0x' + site.addr.toString(16), bytes: before });
            }
          })(SITES[i]);
        }

        // 观察：patch 后是否还有人走到抛出点
        try {
          Interceptor.attach(A(0x16D415B), {
            onEnter: function () {
              c.hits++;
              if (c.hits <= 6) L({ k: 'STILL-THROW', n: c.hits });
            }
          });
          L({ k: 'arm', n: 'THROW@0x16D415B' });
        } catch (e) {}

        out.ok = true;
        out.note = 'armed196(越界跳转 patch) ' + (PATCH ? 'PATCH-ON' : 'OBSERVE');
        out.log = globalThis.__L196;
        globalThis.__STAT196 = function () {
          return { patched: c.patched, stillThrow: c.hits };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L196;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain196 = function () {
      var a = globalThis.__L196 || [];
      globalThis.__L196 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT196 ? globalThis.__STAT196() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
