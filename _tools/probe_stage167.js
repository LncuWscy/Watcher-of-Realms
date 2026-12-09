// 阶段167：客户端握手完成后卡在哪 —— 全量 msgid 观测
//
// 阶段166 实况：客户端握手完成后只发 Net_Idle_CS(10005) 心跳，稳定不断线，
// 但从不发 BigMap_GetInit_CS(30601) / SRPG_GetInit_CS(22401) 等业务包。
//
// 需要判定它卡在哪个前置条件。候选：
//   A) 界面停在某个 UI（登录成功页/公告/选择服务器），根本没进游戏流程
//   B) 收到了 Net_Connect_SC 但内部状态没切到"可进游戏"
//   C) 在等某个服务端推送（Net_SetSkeyExpireTime / 玩家数据 / 主城入口）
//
// 本探针做两件事：
//   ① 全量记录客户端**发出的所有** msgid（不限次数，去重统计）
//   ② 记录 Net_Connect_SC(10102) 到达后客户端的处理结果
//      —— 挂 Handler_Net_Connect_SC.HandleMessage (0x11D93A0, GameServer 家族那个)
//
// 挂 3 点：
//   FIX  0x21FD985              强制同步读（保证链路在跑）
//   SND  0x16D7A20              SendGameRawDataWithSeqId：全部发出 msgid
//   HND  0x11D93A0              GameServer.Handler_Net_Connect_SC.HandleMessage
(function () {
  function apply(exportsObj) {
    exportsObj.arm167 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L167 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L167.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var FIX = !(fixMode === false || fixMode === 'false' || fixMode === 0 || fixMode === '0');

      var ga = null;
      var c = { fix: 0, snd: 0, hnd: 0 };
      var idOrder = [];       // 按时间顺序的全部 msgid
      var idCount = {};       // msgid -> 次数

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① 强制同步读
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

        // ② 全部发出 msgid
        try {
          Interceptor.attach(A(0x16D7A20), {
            onEnter: function () {
              c.snd++;
              var mid = -1;
              try { mid = this.context.rcx.toInt32(); } catch (e) {}
              idCount[mid] = (idCount[mid] || 0) + 1;
              if (idOrder.length < 200) idOrder.push(mid);
              // 只打印非心跳，避免刷屏
              if (mid !== 10005 && c.snd <= 100) {
                L({ k: 'SEND-CS', n: c.snd, msgid: mid, tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'SND@0x16D7A20（全量 msgid）' });
        } catch (e) { L({ k: 'arm-fail', n: 'snd', e: '' + e }); }

        // ③ GameServer.Handler_Net_Connect_SC.HandleMessage
        try {
          Interceptor.attach(A(0x11D93A0), {
            onEnter: function () {
              c.hnd++;
              var p = this.context.rdx;
              var mid = -1;
              try { mid = p.add(0x1c).readS32(); } catch (e) {}
              L({ k: 'HANDLE-NET-CONNECT-SC', n: c.hnd, msgid: mid, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'HND@0x11D93A0 (GameServer.Net_Connect_SC handler)' });
        } catch (e) { L({ k: 'arm-fail', n: 'hnd', e: '' + e }); }

        out.ok = true;
        out.note = 'armed167(业务首包观测) ' + (FIX ? 'FIX-ON' : 'OBSERVE');
        out.log = globalThis.__L167;
        globalThis.__STAT167 = function () {
          var ids = [];
          for (var k in idCount) ids.push(k + ':' + idCount[k]);
          return { fix: c.fix, snd: c.snd, hnd: c.hnd,
                   ids: ids, order: idOrder.slice(0, 60) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L167;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain167 = function () {
      var a = globalThis.__L167 || [];
      globalThis.__L167 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT167 ? globalThis.__STAT167() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
