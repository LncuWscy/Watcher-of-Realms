// 阶段151：破环后的下游效应 —— m_bNetConnectSuccess 是否随之置 1，客户是否开始发包
//
// probe149/150 已确立（本轮硬突破）：
//   ① 游戏服 socket 走**同步读**路径（m_bEnableBlockRead=1）才真正工作
//   ② 把 0x4E 从 0 改 1 后：dlv 3 -> 22，交付 37B × 20 次
//   ③ 37B 正是 Net_Connect_SC 完整帧长（服务端：明文27B 帧37B frame=02 00 00 25 ...）
//   ④ 22 次交付全部进到 receiveCallback_imp，并走到 0x21FF02F 分派前判定
//   => 历史结论「客户端一个字节都读不到」被彻底推翻，自锁环已破。
//
// 遗留：4106 每 ~11.6s 被重建（peer closed -> CONN）。原因待判：
//   路线A 客户端读完握手后因解析失败主动断开重连
//   路线B 服务端重发 6 次后自己关
//   （服务端 game_handle 的 recv 循环在客户端关闭时才退出，日志里 "peer closed" 在前）
//
// 本探针同时回答两个下游问题：
//   ① m_bNetConnectSuccess(+0x2C) 是否因握手到达而变 1 —— probe136 曾测到恒 0
//   ② CheckSendMsgWindow 是否开始真正发送 —— probe133 曾测到 wsend=0
//
// 挂 3 点（跨 2 个函数，间距充足）：
//   NCS  0x16D5870  CheckSendMsgWindow 的 m_bNetConnectSuccess 判定（probe136 同点）
//   FIX  0x21FD985  blockRead 强制同步（保证读循环在跑）
//   SND  0x2201EF0  NetTcpSocket.SendData 入口 —— 客户端到底有没有往外发字节
(function () {
  function apply(exportsObj) {
    exportsObj.arm151 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L151 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L151.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var FIX = !(fixMode === false || fixMode === 'false' || fixMode === 0 || fixMode === '0');

      var ga = null;
      var c = { ncs: 0, flag0: 0, flag1: 0, fix: 0, snd: 0 };
      var sndIds = [];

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

        // ② m_bNetConnectSuccess 判定（+0x2C）
        try {
          Interceptor.attach(A(0x16D5870), {
            onEnter: function () {
              c.ncs++;
              var p = this.context.rax;
              var v = u8(p, 0x2c);
              if (v === 0) c.flag0++; else if (v === 1) c.flag1++;
              if (c.ncs <= 6) {
                L({ k: 'NCS', n: c.ncs, netConnectSuccess: v, tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'NCS@0x16D5870' });
        } catch (e) { L({ k: 'arm-fail', n: 'ncs', e: '' + e }); }

        // ③ SendData 出口：客户端是否真的发包
        try {
          Interceptor.attach(A(0x2201EF0), {
            onEnter: function () {
              c.snd++;
              var mid = -1;
              try { mid = this.context.rdx.toInt32(); } catch (e) {}
              if (sndIds.indexOf(mid) < 0 && sndIds.length < 20) sndIds.push(mid);
              if (c.snd <= 12) {
                L({ k: 'SEND', n: c.snd, msgid: mid, tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'SND@0x2201EF0 (NetTcpSocket.SendData)' });
        } catch (e) { L({ k: 'arm-fail', n: 'snd', e: '' + e }); }

        out.ok = true;
        out.note = 'armed151(下游闸门) ' + (FIX ? 'FIX-ON' : 'OBSERVE');
        out.log = globalThis.__L151;
        globalThis.__STAT151 = function () {
          return { fix: c.fix, ncs: c.ncs, flag0: c.flag0, flag1: c.flag1,
                   snd: c.snd, sndIds: sndIds.slice(0, 20) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L151;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain151 = function () {
      var a = globalThis.__L151 || [];
      globalThis.__L151 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT151 ? globalThis.__STAT151() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
