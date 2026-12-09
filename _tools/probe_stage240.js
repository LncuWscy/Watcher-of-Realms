// 阶段240：把「连接成功」的所有判定条件一次性打出来
//
// 【已完全确证】
//   客户端收到并处理了全部 5 条消息（probe232）：
//     10002/0 → 10102/0 → 22402/0 → 30602/0 → 10008/0
//   Player.log 零异常。
//   SystemData: gameConnected=1 / roleInitReceived=1 / roleInitSent=1
//   代理列表填充段生效（probe199 c2: 0→1）
//
//   但客户端仍然重连。
//
// 【本探针】把 SocketBase.NetTcpSocket 的关键状态字段全打出来：
//   +0x14 _SocketStateInner      (0=Init 1=Connecting 2=Connected 3=Broken 4=Disconnected)
//   +0x48 _bConnectFailed
//   +0x49 _bRecvFailed
//   +0x4a _bSendFailed
//   +0x4b m_bSyncReadOn
//   +0x4d m_bEnableDoubleBuffer
//   +0x4e m_bEnableBlockRead
//   +0x78 _Socket
//   +0xB8 _socketLifecycleVersion
//
// 在收到 10008 之后立刻读，看哪个状态不对。
(function () {
  function apply(exportsObj) {
    exportsObj.arm240 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L240 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L240.push(o); return o;
      };
      var snaps = [];
      var done = false;

      function snap(sock, tag) {
        var o = { tag: tag };
        try { o.state = sock.add(0x14).readS32(); } catch (e) { o.state = -1; }
        try { o.connectFailed = sock.add(0x48).readU8(); } catch (e) {}
        try { o.recvFailed = sock.add(0x49).readU8(); } catch (e) {}
        try { o.sendFailed = sock.add(0x4a).readU8(); } catch (e) {}
        try { o.syncRead = sock.add(0x4b).readU8(); } catch (e) {}
        try { o.doubleBuf = sock.add(0x4d).readU8(); } catch (e) {}
        try { o.blockRead = sock.add(0x4e).readU8(); } catch (e) {}
        try {
          var s = sock.add(0x78).readPointer();
          o.socketNull = (!s || s.isNull()) ? 1 : 0;
        } catch (e) {}
        try { o.lifecycle = sock.add(0xb8).readS32(); } catch (e) {}
        return o;
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 在 OnGameServerMsgReceive 收到 10008 时读 socket 状态
        Interceptor.attach(A(0x16D4180), {
          onEnter: function () {
            var mid = -1;
            try {
              var p = this.context.rcx;
              if (p && !p.isNull()) mid = p.readS32();
            } catch (e) {}
            if (mid !== 10008 || done) return;
            done = true;

            // NetworkUtils 是个静态类，socket 实例通过 Singleton 拿
            // 这里改为扫描已知的 NetTcpSocket 单例引用
            // 简化：直接看 GameServerConfig 的 socket 字段
            var found = null;
            try {
              var cfgKlass = A(0x582FBB0); // 不是 GameServerConfig，仅示意
            } catch (e) {}

            // 用 NetTcpSocket.Update 的 this 缓存
            if (globalThis.__lastSock227) {
              var s1 = snap(globalThis.__lastSock227, 'at-10008');
              snaps.push(s1);
              L(s1);
            } else {
              L({ k: 'NO-SOCK-REF', note: '需要先 hook Update 抓 this' });
            }
          }
        });
        L({ k: 'arm', n: 'SNAP@0x16D4180 (10008 时刻)' });

        // 缓存 NetTcpSocket.Update 的 this
        try {
          Interceptor.attach(A(0x21FD750), {
            onEnter: function () {
              try { globalThis.__lastSock227 = this.context.rcx; } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'CACHE@0x21FD750 (NetTcpSocket.Update)' });
        } catch (e) { L({ k: 'arm-fail', n: 'cache', e: '' + e }); }

        out.ok = true;
        out.note = 'armed240(socket 状态快照)';
        out.log = globalThis.__L240;
        globalThis.__STAT240 = function () { return { snaps: snaps.slice(0, 4) }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L240;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain240 = function () {
      var a = globalThis.__L240 || [];
      globalThis.__L240 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT240 ? globalThis.__STAT240() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
