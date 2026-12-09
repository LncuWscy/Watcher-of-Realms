// 阶段258：NetworkUtilContext 状态机全景（+ 响应序号回填验证）
//
// 【阶段257 实测】
//   4106 链路完整：10001→10002、10101→10102+三条主动推
//   但每轮 **恰好 6.000s** 后 peer closed → 重连
//   6.0 == GameSocketContext.MSG_SEND_TIMEOUT / NetworkUtilContext.RECONNECT_TIMEOUT
//   服务端 build_rsp 的 iRspCmdSeq 恒为 0，而客户端请求 reqseq=172…
//
// 【静态链】
//   0x16D6BC0 CheckNetworkStatus:
//     0x16D6C72 cmp byte[rbx+0x1C],0    ; m_bStartReconnect  → 非0 进重连计时
//     0x16D6CAB comiss xmm0, 10.0       ; RECONNECT_TIMEOUT=6（实测常量 10.0）
//     0x16D6D9A cmp byte[rbx+0x1C],0
//     0x16D6DC6 subss xmm0,[rbx+0x40]   ; S_DIS_ECHO_INTERVAL=20
//   0x16D5740 CheckSendMsgWindow:
//     0x16D586C cmp byte[rax+0x2C],0    ; m_bNetConnectSuccess ★ 0 则整段跳过
//
// 本探针：把 +0x10..+0x48 的全部字段一次打全（快照去重，只记录变化）
(function () {
  function apply(exportsObj) {
    exportsObj.arm258 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L258 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L258.push(o); return o; };

      var lastSig = '';
      var ctxPtr = null;

      function snapshot(tag) {
        if (!ctxPtr) {
          L({ k: 'NOCtx', tag: tag });
          return;
        }
        var o = { k: 'CTX', tag: tag, p: ctxPtr.toString() };
        try { o.b10 = ctxPtr.add(0x10).readU8(); } catch (e) {}
        try { o.f10 = ctxPtr.add(0x10).readFloat(); } catch (e) {}
        try { o.f14 = ctxPtr.add(0x14).readFloat(); } catch (e) {}
        try { o.f18 = ctxPtr.add(0x18).readFloat(); } catch (e) {}
        try { o.b1c = ctxPtr.add(0x1c).readU8(); } catch (e) {}
        try { o.f20 = ctxPtr.add(0x20).readFloat(); } catch (e) {}
        try { o.b24 = ctxPtr.add(0x24).readU8(); } catch (e) {}
        try { o.i28 = ctxPtr.add(0x28).readS32(); } catch (e) {}
        try { o.b2c = ctxPtr.add(0x2c).readU8(); } catch (e) {}
        try { o.i30 = ctxPtr.add(0x30).readS32(); } catch (e) {}
        try { o.b34 = ctxPtr.add(0x34).readU8(); } catch (e) {}
        try { o.i38 = ctxPtr.add(0x38).readS32(); } catch (e) {}
        try { o.i3c = ctxPtr.add(0x3c).readS32(); } catch (e) {}
        try { o.f40 = ctxPtr.add(0x40).readFloat(); } catch (e) {}
        var sig = JSON.stringify(o);
        if (sig === lastSig) return;
        lastSig = sig;
        L(o);
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // CheckNetworkStatus(NetTcpSocket*)：rcx = socket，内部 GetOrCreate 出的 context 在 rbx
        Interceptor.attach(A(0x16D6BC0), {
          onEnter: function () {
            this.__sock = this.context.rcx;
          },
          onLeave: function () {
            // 函数内 context 由 0xF06040 返回，出栈时已丢；改为每次靠外部 gx 缓存
            try {
              if (!ctxPtr && globalThis.__ctxFrom258) ctxPtr = globalThis.__ctxFrom258;
            } catch (e) {}
            snapshot('after-CheckNetworkStatus');
          }
        });
        L({ k: 'arm', n: 'CNS@0x16D6BC0' });

        // GetOrCreate<NetworkUtilContext> 返回处：0x16D6C61 之后 rax=context
        Interceptor.attach(A(0x16D6C66), {
          onEnter: function () {
            try {
              ctxPtr = this.context.rax;
              globalThis.__ctxFrom258 = ctxPtr;
              L({ k: 'CTX-PTR', p: ctxPtr.toString() });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'CTX@0x16D6C66' });

        // CheckSendMsgWindow 的判据
        Interceptor.attach(A(0x16D586C), {
          onEnter: function () {
            var o = { k: 'SENDWIN', v2c: -1 };
            try { o.v2c = this.context.rax.add(0x2c).readU8(); } catch (e) {}
            L(o);
          }
        });
        L({ k: 'arm', n: 'SENDWIN@0x16D586C' });

        // OnGameServerMsgReceive 收到的 msgid + reqseq/rspseq
        Interceptor.attach(A(0x16D4180), {
          onEnter: function () {
            var p = this.context.rcx;
            var o = { k: 'RECV' };
            try { o.mid = p.readS32(); } catch (e) { return; }
            try { o.rspcode = p.add(0x4).readS32(); } catch (e) {}
            try { o.rspseq = p.add(0x8).readU32(); } catch (e) {}
            try { o.reqseq = p.add(0xc).readU32(); } catch (e) {}
            L(o);
          }
        });
        L({ k: 'arm', n: 'RECV@0x16D4180' });

        out.ok = true;
        out.note = 'armed258(NetworkUtilContext 全景)';
        out.log = globalThis.__L258;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L258;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain258 = function () {
      var a = globalThis.__L258 || [];
      globalThis.__L258 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
