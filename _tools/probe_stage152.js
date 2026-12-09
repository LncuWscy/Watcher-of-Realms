// 阶段152：客户端往游戏服发的真实 msgid 与实际字节
//
// 【阶段151 决定性成果】
//   fix  = 1      游戏服 socket 的 m_bEnableBlockRead 0 -> 1
//   ncs  = 2141   CheckSendMsgWindow 的 m_bNetConnectSuccess 判定被走到 2141 次
//   flag1= 2002   ★ m_bNetConnectSuccess == 1 共 2002 次（probe136 曾测得恒 0）
//   snd  = 36     ★ NetTcpSocket.SendData 被调用 36 次（历史一直是 0）
//   sndIds = [10101, 10007]
//
//   => 客户端已经进入正常协议流程：
//        10101 = Net_Connect_CS 的**在线 msgid**（dump.cs 里 CmdId_Net_Connect_CS = 10001，差 100）
//        10007 = CmdId_Net_Exchange_SessionKey_CS（与 dump.cs 一致）
//      即：握手应答 + 会话密钥交换都开始发了。
//
// 【仍未闭环】服务端 4106 的 recv 日志里看不到这些字节（只有 peer closed）。
//   两种可能：
//     A) 客户端 SendData 之后被 CheckSendMsgWindow 的缓存去重/窗口挡住，没真写 socket
//     B) 真写了，但服务端 FrameReader 解析失败提前 return（日志会打 "帧错误"/"解密失败"）
//
// 本探针直接抓客户端**底层真实写出**的字节，一锤定音。
//
// 挂 3 点（跨 3 个函数）：
//   FIX  0x21FD985             强制同步读（保证链路在跑）
//   RAW  0x16D7A20             SendGameRawDataWithSeqId —— msgid 入参 r12d/ecx
//   WRT  0x2201EF0             NetTcpSocket.SendData —— 底层发送
(function () {
  function apply(exportsObj) {
    exportsObj.arm152 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L152 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L152.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var FIX = !(fixMode === false || fixMode === 'false' || fixMode === 0 || fixMode === '0');

      var ga = null;
      var c = { fix: 0, raw: 0, wrt: 0 };
      var rawIds = [];
      var wrtIds = [];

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

        // ② SendGameRawDataWithSeqId：ecx = msgid, rdx = byte[]
        try {
          Interceptor.attach(A(0x16D7A20), {
            onEnter: function () {
              c.raw++;
              var mid = -1, len = -1;
              try { mid = this.context.rcx.toInt32(); } catch (e) {}
              try {
                var arr = this.context.rdx;
                if (arr && !arr.isNull()) len = arr.add(0x18).readS32();
              } catch (e) {}
              if (rawIds.indexOf(mid) < 0 && rawIds.length < 20) rawIds.push(mid);
              if (c.raw <= 16) L({ k: 'RAW', n: c.raw, msgid: mid, arrLen: len, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'RAW@0x16D7A20 (SendGameRawDataWithSeqId)' });
        } catch (e) { L({ k: 'arm-fail', n: 'raw', e: '' + e }); }

        // ③ 底层 SendData：edx = messageID, r8 = byte[], r9d = size
        try {
          Interceptor.attach(A(0x2201EF0), {
            onEnter: function () {
              c.wrt++;
              var mid = -1, size = -1;
              try { mid = this.context.rdx.toInt32(); } catch (e) {}
              try { size = this.context.r9.toInt32(); } catch (e) {}
              if (wrtIds.indexOf(mid) < 0 && wrtIds.length < 20) wrtIds.push(mid);
              if (c.wrt <= 16) L({ k: 'WRT', n: c.wrt, msgid: mid, size: size, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'WRT@0x2201EF0 (SendData)' });
        } catch (e) { L({ k: 'arm-fail', n: 'wrt', e: '' + e }); }

        out.ok = true;
        out.note = 'armed152(发包msgid实测) ' + (FIX ? 'FIX-ON' : 'OBSERVE');
        out.log = globalThis.__L152;
        globalThis.__STAT152 = function () {
          return { fix: c.fix, raw: c.raw, wrt: c.wrt,
                   rawIds: rawIds.slice(0, 20), wrtIds: wrtIds.slice(0, 20) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L152;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain152 = function () {
      var a = globalThis.__L152 || [];
      globalThis.__L152 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT152 ? globalThis.__STAT152() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
