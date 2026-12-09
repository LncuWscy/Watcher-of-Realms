// 阶段168：OnGameServerMsgReceive 是否被调用 —— Net 层到业务层的唯一道口
//
// probe167：hnd=0  GameServer.Handler_Net_Connect_SC.HandleMessage 零命中
//           snd=8  客户端只发 10005 心跳
//
// 服务端确实回了 Net_Connect_SC(10102)（服务端日志可见），
// 但业务 handler 没被触发。分发道口是：
//   NetworkUtils.OnGameServerMsgReceive (0x16D4180)
//   历史 probe122 曾测得 recv=0（当时的结论是"包没投递到游戏服处理器"）
//
// 本探针判定：
//   ONRECV 有命中 -> Net 层收到并交付，问题在更下游的 msgid 匹配/家族分派
//   ONRECV 零命中 -> 服务端回的包根本没被当成游戏消息（帧/magic 不匹配）
//
// 挂 3 点：
//   FIX     0x21FD985   强制同步读
//   ONRECV  0x16D4180   NetworkUtils.OnGameServerMsgReceive
//   MSGRCV  0x16D9E30   NetworkUtils.DispatchNotifyPush（对照）
(function () {
  function apply(exportsObj) {
    exportsObj.arm168 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L168 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L168.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var FIX = !(fixMode === false || fixMode === 'false' || fixMode === 0 || fixMode === '0');

      var ga = null;
      var c = { fix: 0, onrecv: 0, push: 0 };
      var mids = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x21FD985), {
            onEnter: function () {
              var self = this.context.rdi;
              if (FIX && u8(self, 0x4e) === 0) {
                try { self.add(0x4e).writeU8(1); c.fix++; } catch (e) {}
              }
            }
          });
          L({ k: 'arm', n: 'FIX@0x21FD985', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'fix', e: '' + e }); }

        // OnGameServerMsgReceive(ReturnMsg msg)
        try {
          Interceptor.attach(A(0x16D4180), {
            onEnter: function () {
              c.onrecv++;
              var mid = -1, rsp = -1;
              try {
                var p = this.context.rcx;
                if (p && !p.isNull()) {
                  mid = p.add(0x1c).readS32();
                  rsp = p.add(0x20).readS32();
                }
              } catch (e) {}
              if (mids.length < 40) mids.push(mid);
              if (c.onrecv <= 20) {
                L({ k: 'ONRECV', n: c.onrecv, msgid: mid, rspcode: rsp, tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'ONRECV@0x16D4180 (NetworkUtils.OnGameServerMsgReceive)' });
        } catch (e) { L({ k: 'arm-fail', n: 'onrecv', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D9E30), {
            onEnter: function () {
              c.push++;
              if (c.push <= 8) L({ k: 'PUSH', n: c.push, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'PUSH@0x16D9E30 (DispatchNotifyPush)' });
        } catch (e) { L({ k: 'arm-fail', n: 'push', e: '' + e }); }

        out.ok = true;
        out.note = 'armed168(Net层分发) ' + (FIX ? 'FIX-ON' : 'OBSERVE');
        out.log = globalThis.__L168;
        globalThis.__STAT168 = function () {
          return { fix: c.fix, onrecv: c.onrecv, push: c.push, mids: mids.slice(0, 40) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L168;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain168 = function () {
      var a = globalThis.__L168 || [];
      globalThis.__L168 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT168 ? globalThis.__STAT168() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
