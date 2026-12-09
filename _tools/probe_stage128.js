// 阶段128：读出 xmm0 真实数值 —— 判定「间隔闸」到底卡在哪一侧
//
// 已确立（probe126/127 干净观测，均不挂函数入口）：
//   g1=2441（0x16D6F2B 闸1命中），闸1读数 b1C_startReconnect=0
//   g2=2159（0x16D6F5F 闸2命中），闸2读数 f14_lastTime=0, f18_interval=3000
//   send=0（0x16D6FA4 真正发送点零命中，45s 观察期内始终为 0）
//
// 闸2 逻辑：0x16D6F5F subss xmm0,[rbx+0x14] / 0x16D6F64 comiss xmm0,[rbx+0x18] / jbe 早退
//   即 (xmm0 - lastTime) <= interval ? 早退 : 发送
//   lastTime=0, interval=3000 -> 需要 xmm0 > 3000 才会发送
//   所以 xmm0 是「当前时间」的量纲关键：秒 -> 需 3000 秒(50分钟)；毫秒 -> 需 3 秒
//
// 本探针只挂闸2，直接读 xmm0 的低 32 位浮点值（subss 前 xmm0 就是时间来源）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm128 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L128 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L128.push(o); return o;
      };

      var ga = null;
      var c = { g2: 0, dumped: 0 };
      var samples = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D6F5F), {
            onEnter: function () {
              c.g2++;
              if (c.dumped >= 8) return;
              c.dumped++;
              var o = { k: 'G2', n: c.dumped };
              try {
                // xmm0 是 16 字节；subss 用的是低 32 位（float）
                var ab = this.context.xmm0;
                var u8 = new Uint8Array(ab);
                var dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
                o.xmm0_f32 = dv.getFloat32(0, true);
                var rbx = this.context.rbx;
                if (!rbx.isNull()) {
                  o.lastTime = rbx.add(0x14).readFloat();
                  o.interval = rbx.add(0x18).readFloat();
                  o.diff = o.xmm0_f32 - o.lastTime;
                  o.willSend = (o.diff > o.interval);
                }
              } catch (e) { o.readErr = '' + e; }
              samples.push(o);
              L(o);
            }
          });
          L({ k: 'arm', n: '闸门2@0x16D6F5F(读xmm0)' });
        } catch (e) { L({ k: 'arm-fail', n: 'g2', e: '' + e }); }

        out.ok = true;
        out.note = 'armed128(xmm0数值)';
        out.log = globalThis.__L128;
        globalThis.__STAT128 = function () { return { g2: c.g2, samples: samples.slice(0, 8) }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L128;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain128 = function () {
      var a = globalThis.__L128 || [];
      globalThis.__L128 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT128 ? globalThis.__STAT128() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
