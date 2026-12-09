// 阶段36：最后一击 —— 在提交入口读出 ReturnMsg.messageid，确认 8 号是否真的入队
//
// 已确证：r9 = &ReturnMsg（0x21F985F mov r13,r9）
// ReturnMsg 布局（dump.cs 权威）：
//   0x00 messageid (int)
//   0x04 rspcode   (int)
//   0x08 rspseq    (uint)
//   0x0C reqseq    (uint)
//   0x10 bt        (SdpString)
//   0x20 errorbt   (SdpString)
//   0x30 datatime  (ulong)
//   0x38 m_SdpWrapper (ISdpStruct*)
//
// 本探针在 TryCommitReturnMessageIfCurrent(0x21F9840) 入口读 r9->messageid：
//   → 如果出现 8，说明 8 确实走到了提交
//   → 如果只有 2，说明 8 在更早的地方就被丢弃/崩掉了
// 同时读 0x21F99CB 处（真正入队那一步）的对象。
// 只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm36 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L36 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L36.push(o); return o; };
      var seen = {};
      globalThis.__SEEN36 = seen;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 提交入口：r9 = &ReturnMsg
        Interceptor.attach(A(0x21F9840), {
          onEnter: function (args) {
            var rec = { k: 'COMMIT-IN' };
            try {
              var m = args[3];              // r9
              rec.ptr = m.toString();
              if (!m.isNull()) {
                rec.msgid = m.add(0x00).readS32();
                rec.rspcode = m.add(0x04).readS32();
                rec.reqseq = m.add(0x0c).readU32();
                rec.wrapper38 = m.add(0x38).readPointer().toString();
                seen[rec.msgid] = (seen[rec.msgid] || 0) + 1;
              } else {
                rec.null = true;
              }
            } catch (e) { rec.err = '' + e; }
            L(rec);
          },
          onLeave: function (ret) {
            try { L({ k: 'COMMIT-OUT', ret: ret.toInt32() }); } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'TryCommitReturnMessageIfCurrent', rva: '0x21F9840' });

        // 消费者入口（对照）
        Interceptor.attach(A(0x21FCFF0), {
          onEnter: function () { L({ k: 'CONSUMER' }); }
        });
        L({ k: 'arm', n: 'HandleReturnMessage', rva: '0x21FCFF0' });

        out.ok = true;
        out.note = 'armed36';
        out.log = globalThis.__L36;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L36;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain36 = function () {
      var a = globalThis.__L36 || [];
      globalThis.__L36 = [];
      var s = {}, src = globalThis.__SEEN36 || {};
      for (var k in src) s[k] = src[k];
      return JSON.stringify({ log: a, committedMsgIds: s });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
