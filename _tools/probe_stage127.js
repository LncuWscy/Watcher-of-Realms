// 阶段127：单独锁定闸门2（间隔比较）—— 与闸门1 拉开，避免互相覆写
//
// probe126 干净观测（不挂函数入口）：
//   g1=2441（0x16D6F2B 判定命中 2441 次）
//   send=0（0x16D6FA4 真正发送点零命中）
//   闸1 读数：b1C_startReconnect=0, f14_lastTime=0, f18_interval=3000
//   45 秒观察期内 send 始终为 0，f14_lastTime 恒为 0（从未成功发送过）
//
// 但同一轮里闸门2 的 hook（0x16D6F5F）零命中 ——
// 它离闸门1（0x16D6F2B）只差 0x34 字节，必然被互相覆写（阶段58已确立的教训）。
//
// 本探针只挂 2 点，距离 0x79 字节，专注闸门2：
//   0x16D6F5F  subss xmm0,[rbx+0x14]   读 rbx 字段与当前 xmm0
//   0x16D6FA4  mov ecx,0x2717          真正发送点
//
// 判定：
//   闸门2 命中且 send=0  -> 确认「间隔未到」是唯一拦截原因（f18_interval=3000 太大）
//   闸门2 零命中         -> 早退发生在闸门1，需回头查 m_bStartReconnect 的真实地址
(function () {
  function apply(exportsObj) {
    exportsObj.arm127 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L127 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L127.push(o); return o;
      };

      var ga = null;
      var c = { g2: 0, send: 0, dumped: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D6F5F), {
            onEnter: function () {
              c.g2++;
              if (c.dumped < 6) {
                c.dumped++;
                var rbx = this.context.rbx;
                var o = { k: 'G2', n: c.dumped, rbx: rbx.isNull() ? 'NULL' : rbx.toString() };
                if (!rbx.isNull()) {
                  try {
                    o.f14_lastTime = rbx.add(0x14).readFloat();
                    o.f18_interval = rbx.add(0x18).readFloat();
                    o.xmm0 = this.context.xmm0.toString();
                  } catch (e) { o.readErr = '' + e; }
                }
                L(o);
              }
            }
          });
          L({ k: 'arm', n: '闸门2@0x16D6F5F' });
        } catch (e) { L({ k: 'arm-fail', n: 'g2', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D6FA4), {
            onEnter: function () {
              c.send++;
              if (c.send <= 8) L({ k: 'REAL-SEND', n: c.send, msid: 10007 });
            }
          });
          L({ k: 'arm', n: '发送点@0x16D6FA4' });
        } catch (e) { L({ k: 'arm-fail', n: 'send', e: '' + e }); }

        out.ok = true;
        out.note = 'armed127(单锁闸门2)';
        out.log = globalThis.__L127;
        globalThis.__STAT127 = function () { return { g2: c.g2, send: c.send }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L127;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain127 = function () {
      var a = globalThis.__L127 || [];
      globalThis.__L127 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT127 ? globalThis.__STAT127() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
