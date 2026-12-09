// 阶段34：验证「消息入队后没有被消费」——队列积压是否就是崩溃原因
//
// 已确证链路：
//   3.562  BufferPool.GetBuffer
//   3.563  Marshal.AllocHGlobal / Copy
//   3.564  PackUtil.DecodeMsgBody
//   3.564  TryCommitReturnMessageIfCurrent  → 消息入队 [socket+0xa0] (_lReturnMsg)
//   之后   0x21FCFF0 HandleReturnMessage **零命中** → 队列没被消费
//   3.6s+  堆损坏
//
// 而回 Auth-only（不回复公告）时，进程活 17s+ 且 DecodeMsgBody 调用 35+ 次，
// 说明「正常工作时队列是被消费的」。
//
// 假设：8 号响应入队成功，但消费侧（HandleReturnMessage）没有跑，
//       导致 ReturnMsg（含 SdpString 引用 + Marshal 分配的非托管块）积压/泄漏，
//       最终在堆上表现为 0xc0000374。
//
// 本探针：观测队列长度变化 + 消费入口是否被调用。
//   Q1 [socket+0xa0] 的 Count（Queue<ReturnMsg>：+0x20 是 size 或 count 字段）
//   Q2 HandleReturnMessage(0x21FCFF0) 与 Update(0x21FD750) 是否被调用
//   Q3 对照：TryCommitReturnMessageIfCurrent 被调用几次
// 只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm34 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L34 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L34.push(o); return o; };
      var commits = 0;
      var consumed = 0;
      var updates = 0;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // Q3: 入队
        Interceptor.attach(A(0x21F9840), {
          onEnter: function () { commits++; },
          onLeave: function (ret) {
            try {
              L({ k: 'COMMIT', ret: ret.toInt32(), total: commits });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'TryCommitReturnMessageIfCurrent', rva: '0x21F9840' });

        // Q2: 消费入口
        Interceptor.attach(A(0x21FCFF0), {
          onEnter: function () { consumed++; L({ k: 'CONSUME', total: consumed }); }
        });
        L({ k: 'arm', n: 'HandleReturnMessage', rva: '0x21FCFF0' });

        // Update 轮询（驱动消费的定时器）
        Interceptor.attach(A(0x21FD750), {
          onEnter: function () { updates++; },
          onLeave: function () {
            // 每 500 次打一条，避免刷屏
            if (updates % 500 === 1) L({ k: 'UPDATE', total: updates });
          }
        });
        L({ k: 'arm', n: 'NetTcpSocket.Update', rva: '0x21FD750' });

        // 队列长度采样：在 COMmit 之后读 [rcx+0xa0] 缓存
        Interceptor.attach(A(0x21F99CB), {
          onEnter: function () {
            try {
              var q = this.context.rdi.add(0xa0).readPointer();
              var cnt = -1;
              if (!q.isNull()) {
                // Queue<T> 的 _size 通常在 +0x20
                try { cnt = q.add(0x20).readS32(); } catch (e) {}
              }
              L({ k: 'QUEUE', ptr: q.toString(), size: cnt, commits: commits,
                  consumed: consumed });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'queue-access', rva: '0x21F99CB' });

        out.ok = true;
        out.note = 'armed34';
        out.log = globalThis.__L34;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L34;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain34 = function () {
      var a = globalThis.__L34 || [];
      globalThis.__L34 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
