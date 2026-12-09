// 阶段132：修正阶段131 的分支语义 + 追踪那唯一一次真正发送
//
// 【重要更正】阶段131 把分支方向读反了：
//   0x16D8513  test al, al
//   0x16D8515  je 0x16D85B4        ← al==0（未命中）时【跳转】，即继续发送
//   0x16D851B~ 0x16D8591           ← al!=0（命中）时落到这里：FormatUInt32 +
//                                     String.Concat + Debug.LogError，然后 ret 放弃
//   所以：
//     al=0 (miss) -> 真正进入发送路径
//     al=1 (hit)  -> 打一条错误日志后直接返回，不发
//   阶段131 实测 cache=24, al=1 有 23 次, al=0 有 1 次
//   => 只有第 1 次真正尝试发送，之后 23 次全被判"缓存里已有同 msgid"而放弃。
//
// 而那唯一 1 次发送，服务端依然收到 0 字节。
// 本探针追踪这一次发送走到底的路径：
//   0x16D85B4  未命中分支入口（继续发送）
//   0x16D8672  call 0x1E210B0
//   0x16D86F4  call 0x16D7A20   SendGameRawDataWithSeqId
//   0x16D8744  call 0x3CF1EA0
//   0x16D8794  call 0x135B530
//
// 挂 3 点（不同函数/相距远）：
//   SEND  0x16D85B4  未命中后继续发送的入口
//   SEQ   0x16D7A20  SendGameRawDataWithSeqId
//   W1    0x135B530  （发送链末端之一）
(function () {
  function apply(exportsObj) {
    exportsObj.arm132 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L132 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L132.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { send: 0, seqd: 0, w1: 0, seqdIn: 0, seqdOut: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D85B4), {
            onEnter: function () {
              c.send++;
              if (c.send <= 6) L({ k: 'SEND-PATH', n: c.send, tid: tid(),
                ebx: this.context.rbx.toInt32() });
            }
          });
          L({ k: 'arm', n: '发送路径@0x16D85B4' });
        } catch (e) { L({ k: 'arm-fail', n: 'send', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D7A20), {
            onEnter: function () {
              c.seqdIn++;
              if (c.seqdIn <= 6) L({ k: 'SEQ-RAW-IN', n: c.seqdIn, tid: tid(),
                ecx: this.context.rcx.toInt32(), edx: this.context.rdx.toInt32() });
            },
            onLeave: function () {
              c.seqdOut++;
              if (c.seqdOut <= 6) L({ k: 'SEQ-RAW-OUT', n: c.seqdOut, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'SendGameRawDataWithSeqId@0x16D7A20' });
        } catch (e) { L({ k: 'arm-fail', n: 'seqd', e: '' + e }); }

        try {
          Interceptor.attach(A(0x135B530), {
            onEnter: function () { c.w1++; if (c.w1 <= 6) L({ k: 'W1', n: c.w1, tid: tid() }); }
          });
          L({ k: 'arm', n: '发送链@0x135B530' });
        } catch (e) { L({ k: 'arm-fail', n: 'w1', e: '' + e }); }

        out.ok = true;
        out.note = 'armed132(追踪唯一发送)';
        out.log = globalThis.__L132;
        globalThis.__STAT132 = function () {
          return { send: c.send, seqdIn: c.seqdIn, seqdOut: c.seqdOut, w1: c.w1 };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L132;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain132 = function () {
      var a = globalThis.__L132 || [];
      globalThis.__L132 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT132 ? globalThis.__STAT132() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
