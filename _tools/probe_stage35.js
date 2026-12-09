// 阶段35：修正上轮的观测缺陷，真正枚举 DisPatch 注册表 + 定位谁消费了 msgid=8
//
// 上轮（阶段19 p43）的错误：
//   AddSdpEvent(Type socketType, int iMsgID, OnSdpMsgRetCallback cb) 是静态方法，
//   参数在 rcx / rdx / r8，而探针用了 args[1]（= rdx = socketType）→ msgid 读错。
//   正确应读 args[1] 之前的 args[1]？不对：args[0]=rcx=socketType,
//   args[1]=rdx=iMsgID, args[2]=r8=callback。
//   ★ 实际上 args[1] 就是 rdx = iMsgID —— 但静态方法可能没有 this，
//     所以 rcx 就是第一个参数 socketType。这一层需要现场验证。
//
// 本探针改用「先把三个参数全打出来」的方式，不再猜哪个是 msgid。
//
// 同时解决上轮第 6 节第 2/3 条：
//   * 0x21FD3D0（把消息交给上层回调）读 rcx = delegate target
//   * 0x21FD381..0x21FD3D5 之间逐点打点，看 8 号消费时走到第几条
//
// 只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm35 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L35 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L35.push(o); return o; };
      var order = [];
      globalThis.__ORDER35 = order;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ---- 1) AddSdpEvent：三个参数全打，不猜 ----
        Interceptor.attach(A(0xE110F0), {
          onEnter: function (args) {
            var rec = { k: 'AddSdpEvent' };
            try {
              rec.rcx = args[0].toString();
              rec.rdx_asInt = args[1].toInt32();
              rec.r8 = args[2].toString();
            } catch (e) { rec.err = '' + e; }
            L(rec);
          }
        });
        L({ k: 'arm', n: 'AddSdpEvent(全参数)', rva: '0xE110F0' });

        // ---- 2) 消费循环逐点：0x21FD360 起，每 8 字节一个点 ----
        var seq = [
          [0x21FD360, 'loop-head'],
          [0x21FD370, 'size-check'],
          [0x21FD37A, 'peek-arg'],
          [0x21FD381, 'peek-call'],
          [0x21FD386, 'peek-ret'],
          [0x21FD391, 'this-check'],
          [0x21FD3C6, 'invoke-arg'],
          [0x21FD3D0, 'invoke-call'],
          [0x21FD3D5, 'closing-check']
        ];
        seq.forEach(function (p) {
          try {
            Interceptor.attach(A(p[0]), {
              onEnter: function () {
                order.push(p[1]);
                // 只在 invoke-call 打详细值，其余只记录顺序，避免刷屏
                if (p[1] === 'invoke-call') {
                  try {
                    var base = this.context.rbp.add(0xb0);
                    L({ k: 'INVOKE', msgid: base.add(0).readS32(),
                        target: this.context.rcx.toString(),
                        order: order.slice() });
                  } catch (e) { L({ k: 'INVOKE-err', e: '' + e }); }
                }
                if (order.length > 200) order.length = 0;
              }
            });
            L({ k: 'arm', n: p[1], rva: '0x' + p[0].toString(16) });
          } catch (e) {
            L({ k: 'arm-fail', n: p[1], e: '' + e });
          }
        });

        out.ok = true;
        out.note = 'armed35';
        out.log = globalThis.__L35;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L35;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain35 = function () {
      var a = globalThis.__L35 || [];
      globalThis.__L35 = [];
      var o = globalThis.__ORDER35 || [];
      return JSON.stringify({ log: a, lastOrder: o.slice(-40) });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
