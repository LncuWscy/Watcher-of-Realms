// 阶段274：抓 OutGameServerMsgReceive 之前的分发点，看 10102 到底卡在哪
//
// 【probe232 实测】
//   OnGameServerMsgReceive 只收到 10002/0，然后一条 msgid=-1
//   10102 完全没有进入 —— 说明它在**投递前**就被丢弃或解析失败
//
// 【静态链】
//   NetTcpSocket.HandleReturnMessage(0x21FCFF0) 从队列取 ReturnMsg 并分发
//   NetworkUtils.OnGameServerMsgReceive(0x16D4180) 是最终处理
//   中间应该有 SocketBase.CheckReturnMessage(0x66C5D0 = 空) 或基类分发
//
// 本探针：
//   ① hook HandleReturnMessage，打印每条 ReturnMsg 的 msgid/rspcode/reqseq
//   ② hook 0x16D4180 入口的 ReturnMsg（已验证 +0x0 是 msgid）
//   ③ 同时 hook 0x21FD750 (NetTcpSocket.Update) 里读队列长度
(function () {
  function apply(exportsObj) {
    exportsObj.arm274 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L274 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L274.push(o); return o; };
      var recvN = 0;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① HandleReturnMessage(NetTcpSocket* this, ReturnMsg)
        Interceptor.attach(A(0x21FCFF0), {
          onEnter: function () {
            if (recvN >= 12) return;
            recvN++;
            var o = { k: 'HRM', n: recvN };
            try {
              var rm = this.context.rdx;   // ReturnMsg 通常是结构体指针
              o.mid = rm.readS32();
              o.code = rm.add(0x4).readS32();
              o.rspseq = rm.add(0x8).readU32();
              o.reqseq = rm.add(0xc).readU32();
            } catch (e) { o.err = '' + e; }
            L(o);
          }
        });
        L({ k: 'arm', n: 'HRM@0x21FCFF0' });

        // ② 最终处理点（只记前 12 条，避免刷屏）
        var n2 = 0;
        Interceptor.attach(A(0x16D4180), {
          onEnter: function () {
            if (n2 >= 12) return;
            n2++;
            var o = { k: 'RECV', n: n2 };
            try {
              var p = this.context.rcx;
              o.mid = p.readS32();
              o.code = p.add(0x4).readS32();
              o.reqseq = p.add(0xc).readU32();
            } catch (e) { o.err = '' + e; }
            L(o);
          }
        });
        L({ k: 'arm', n: 'RECV@0x16D4180' });

        out.ok = true;
        out.note = 'armed274(10102 分发路径)';
        out.log = globalThis.__L274;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L274;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain274 = function () {
      var a = globalThis.__L274 || [];
      globalThis.__L274 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
