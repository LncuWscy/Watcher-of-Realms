// 阶段129：patch 间隔闸 —— 验证「客户端不发包」是否唯一由 interval 造成
//
// 阶段128 决定性读数（probe128，干净观测）：
//   xmm0_f32 = 2.87      ← 游戏运行时间，单位【秒】
//   lastTime = 0
//   interval = 3000      ← 单位【秒】(若为毫秒则应 3)
//   diff     = 2.87
//   willSend = (2.87 > 3000) = false
//
// => 默认 interval=3000 秒 意味着客户端要跑满 50 分钟才发第一个 Exchange_SessionKey。
//    这个值本该被服务端 Cmd_Net_Connect_SC.iExchangeInterval(+0x10) 覆盖，
//    而覆盖发生在收到 Connect_SC 之后；可服务端发的 Connect_SC 客户端又不处理
//    （probe122 recv=0），于是形成死锁。
//
// 本探针在闸2 判定处直接把 interval 改成 1 秒，其余一概不动：
//   若客户端立刻发出 Exchange_SessionKey（服务端能收到字节）-> 链路彻底打通，
//   剩下的只是「Connect_SC 的封装格式」问题；
//   若仍不发 -> interval 不是唯一原因。
//
// 只挂 1 点：0x16D6F64（comiss 之前），写入 [rbx+0x18]=1.0。
(function () {
  function apply(exportsObj) {
    exportsObj.arm129 = function (newInterval) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L129 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L129.push(o); return o;
      };

      var ga = null;
      var c = { g2: 0, patched: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };
        var iv = (newInterval === undefined || newInterval === null) ? 1.0 : Number(newInterval);

        try {
          Interceptor.attach(A(0x16D6F64), {
            onEnter: function () {
              c.g2++;
              var rbx = this.context.rbx;
              if (!rbx.isNull()) {
                try {
                  var old = rbx.add(0x18).readFloat();
                  rbx.add(0x18).writeFloat(iv);
                  c.patched++;
                  if (c.patched <= 6) L({ k: 'PATCH-IV', n: c.patched,
                    old: old, now: iv, rbx: rbx.toString() });
                } catch (e) { if (c.patched === 0) L({ k: 'patch-err', e: '' + e }); }
              }
            }
          });
          L({ k: 'arm', n: 'patched interval@0x16D6F64 -> ' + iv });
        } catch (e) { L({ k: 'arm-fail', n: 'g2', e: '' + e }); }

        out.ok = true;
        out.note = 'armed129(interval补丁=' + iv + ')';
        out.log = globalThis.__L129;
        globalThis.__STAT129 = function () { return { g2: c.g2, patched: c.patched }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L129;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain129 = function () {
      var a = globalThis.__L129 || [];
      globalThis.__L129 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT129 ? globalThis.__STAT129() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
