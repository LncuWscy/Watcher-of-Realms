// 阶段232：用正确的 ReturnMsg 布局读 msgid（+0x0，不是 +0x1c）
//
// 【dump.cs 铁证】
//   public struct ReturnMsg {
//     public int  messageid;   // 0x0
//     public int  rspcode;     // 0x4
//     public uint rspseq;      // 0x8
//     public uint reqseq;      // 0xC
//     public SdpString bt;     // 0x10
//     public SdpString errorbt;// 0x20
//     public ulong datatime;   // 0x30
//     public ISdpStruct m_SdpWrapper; // 0x38
//   }
//
// 之前所有探针都读 +0x1c（凭空假设），拿到的是 datatime 附近，
// 所以 ids 一直是同一个固定值（431/526/637/639...）—— 那是时间戳低位。
//
// 本探针用 +0x0 正确读取，重建客户端真实的收发时序。
(function () {
  function apply(exportsObj) {
    exportsObj.arm232 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L232 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L232.push(o); return o;
      };
      var msgs = [];
      var c = { n: 0 };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // OnGameServerMsgReceive(void* this, ReturnMsg retMsg, MethodInfo*)
        // ReturnMsg 按值传递：x64 下 messageid/rspcode 在 rdx，rspseq/reqseq 在 r8
        // 但 il2cpp 对 struct 常按指针传，因此两种都试。
        Interceptor.attach(A(0x16D4180), {
          onEnter: function () {
            c.n++;
            var mid = -1, code = -1, rspseq = -1;

            // 尝试 A：rcx 指向 ReturnMsg（0x16D41B2 mov rdi,rcx 实证）
            try {
              var pp = this.context.rcx;
              if (pp && !pp.isNull()) {
                var vv = pp.readS32();
                if (vv > 0 && vv < 1000000) {
                  mid = vv;
                  code = pp.add(4).readS32();
                }
              }
            } catch (e) {}
            try {
              var packed = this.context.rdx;
              var lo = packed.and(0xffffffff).toInt32();
              // 合理 msgid 范围 1 ~ 999999
              if (lo > 0 && lo < 1000000) {
                mid = lo;
                code = packed.shr(32).toInt32();
              }
            } catch (e) {}

            // 尝试 B：rdx 是指向 ReturnMsg 的指针
            if (false) {
              try {
                var p = this.context.rdx;
                if (p && !p.isNull()) {
                  var v = p.readS32();
                  if (v > 0 && v < 1000000) {
                    mid = v;
                    code = p.add(4).readS32();
                  }
                }
              } catch (e) {}
            }

            if (msgs.length < 60) msgs.push(mid + '/' + code);
            if (c.n <= 8) L({ k: 'RECV-MSG', n: c.n, msgid: mid, rspcode: code });
          }
        });
        L({ k: 'arm', n: 'RECV@0x16D4180' });

        out.ok = true;
        out.note = 'armed232(ReturnMsg +0x0 正确布局)';
        out.log = globalThis.__L232;
        globalThis.__STAT232 = function () {
          return { n: c.n, msgs: msgs.slice(0, 60) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L232;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain232 = function () {
      var a = globalThis.__L232 || [];
      globalThis.__L232 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT232 ? globalThis.__STAT232() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
