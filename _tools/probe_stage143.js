// 阶段143：接收循环是否被驱动 —— Update / readData / BeginReceive 三层同时判定
//
// 【前置修正（阶段142 的错误解释）】dump.cs 权威字段布局：
//   SocketBase:
//     +0x48 _bConnectFailed
//     +0x49 _bRecvFailed
//     +0x4A _bSendFailed        <- probe142 误当作「socket 模式位」
//     +0x4B m_bSyncReadOn
//     +0x4C m_bSocketErrorBreak
//     +0x4D m_bEnableDoubleBuffer
//     +0x4E m_bEnableBlockRead  <- Update 里 readData 的开关（cmp [rdi+0x4e],0 / jne 跳过）
//   NetTcpSocket:
//     +0x78 _Socket
//     +0x88 _GameMsgRecvBuffer
//     +0x90 _GameMsgRecvBufferBack
//     +0x98 m_bError
//     +0xA0 _lReturnMsg
//     +0xA8 _lReturnMsgTemp
//     +0xB0 _uiLastFrameID   (uint)
//     +0xB4 _isClosing
//     +0xB5 _isClosed
//     +0xB8 _socketLifecycleVersion (int)
//
// 静态事实（本轮实测，全部 `dis_pe.py` 直读）：
//   0x21FC360 ConnectCBImpl 内**没有** call readData —— 连接成功不启动读循环
//   0x21FCAF0 readData(带参) 全 .text 零 call
//   0x21FC950 readData       全 .text 零 call（唯一直接调用点在 Update 内 0x21FE551）
//   0x21FD750 Update 内：
//       0x21FE502 mov rax,[rdi+0xA8] / test / je 0x21FEA2A
//       0x21FE512 cmp dword ptr [rax+0x20],0
//       0x21FE546 cmp byte ptr [rdi+0x4E],0
//       0x21FE54A jne 0x21FE556            <- m_bEnableBlockRead!=0 则跳过 readData
//       0x21FE551 call 0x21FC950           <- readData
//
// 本探针挂 4 点，跨 3 个函数（遵守「单函数 ≤4 点、间距 >0x60」）：
//   UPD    0x21FD750  NetTcpSocket.Update 入口         —— Update 到底有没有被驱动
//   GATE   0x21FE546  cmp byte ptr[rdi+0x4E]           —— 读循环开关的实时值
//   RD     0x21FC950  NetTcpSocket.readData 入口       —— 读循环是否启动
//   BCB    0x21FEE10  receiveCallback_imp 入口         —— 是否真收到数据（对照 probe140）
//
// 判定：
//   UPD 有命中 & RD 有命中 -> 读循环在跑，问题在数据/帧解析
//   UPD 有命中 & RD 零命中 -> 被 GATE(0x4E) 挡住，或 0xA8 队列空
//   UPD 零命中             -> Update 根本没被调度（上层 GameLoop 没驱动这个 socket）
(function () {
  function apply(exportsObj) {
    exportsObj.arm143 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L143 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L143.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');

      var ga = null;
      var c = { upd: 0, gate: 0, gate0: 0, gate1: 0, rd: 0, bcb: 0 };
      var samples = [];
      var rdSock = [];

      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var u32 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU32(); } catch (e) {}
        return -1;
      };
      var ptrv = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readPointer(); } catch (e) {}
        return null;
      };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① Update 入口
        try {
          Interceptor.attach(A(0x21FD750), {
            onEnter: function () {
              c.upd++;
              if (c.upd <= 6) {
                var self = this.context.rcx;
                L({ k: 'UPDATE', n: c.upd, tid: tid(),
                  self: self.isNull() ? 'NULL' : self.toString(),
                  sendFail: u8(self, 0x4a), syncRead: u8(self, 0x4b),
                  blockRead: u8(self, 0x4e), err: u8(self, 0x98),
                  closing: u8(self, 0xb4), closed: u8(self, 0xb5),
                  qTemp: ptrv(self, 0xa8) ? 'nonnull' : 'null' });
              }
            }
          });
          L({ k: 'arm', n: 'Update@0x21FD750' });
        } catch (e) { L({ k: 'arm-fail', n: 'upd', e: '' + e }); }

        // ② readData 开关（m_bEnableBlockRead）
        try {
          Interceptor.attach(A(0x21FE546), {
            onEnter: function () {
              c.gate++;
              var self = this.context.rdi;
              var v = u8(self, 0x4e);
              if (v === 0) c.gate0++; else c.gate1++;
              if (samples.length < 10) samples.push(v);
              if (c.gate <= 6) {
                var q = ptrv(self, 0xa8);
                L({ k: 'GATE-0x4E', n: c.gate, m_bEnableBlockRead: v,
                  qTempNull: q ? 0 : 1, tid: tid() });
              }
              if (FIX && v !== 0) {
                // 把 m_bEnableBlockRead 置 0，强制走 readData 分支
                try { self.add(0x4e).writeU8(0); } catch (e) {}
              }
            }
          });
          L({ k: 'arm', n: 'GATE@0x21FE546 (m_bEnableBlockRead)', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'gate', e: '' + e }); }

        // ③ readData 入口
        try {
          Interceptor.attach(A(0x21FC950), {
            onEnter: function () {
              c.rd++;
              var self = this.context.rcx;
              var s = 0;
              try { if (!self.isNull()) s = self.toInt32(); } catch (e) {}
              if (rdSock.indexOf(s) < 0 && rdSock.length < 8) rdSock.push(s);
              if (c.rd <= 8) {
                L({ k: 'READDATA', n: c.rd, self: self.isNull() ? 'NULL' : self.toString(),
                  sock: u8(self, 0xb4) === -1 ? '?' : 'ok', tid: tid(),
                  recvBuf: ptrv(self, 0x88) ? 'nonnull' : 'null',
                  qLen: u32(self, 0xa0) });
              }
            }
          });
          L({ k: 'arm', n: 'readData@0x21FC950' });
        } catch (e) { L({ k: 'arm-fail', n: 'rd', e: '' + e }); }

        // ④ receiveCallback_imp（对照 probe140 的 net=3）
        try {
          Interceptor.attach(A(0x21FEE10), {
            onEnter: function () {
              c.bcb++;
              if (c.bcb <= 8) {
                var self = this.context.rcx;
                L({ k: 'RECVIMP', n: c.bcb, self: self.isNull() ? 'NULL' : self.toString(),
                  nRetLen: this.context.rdx.toInt32 ? this.context.rdx.toInt32() : -999,
                  tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'receiveCallback_imp@0x21FEE10' });
        } catch (e) { L({ k: 'arm-fail', n: 'bcb', e: '' + e }); }

        out.ok = true;
        out.note = 'armed143(Update/readData/BeginReceive) ' + (FIX ? 'FIX-BLOCKREAD' : 'OBSERVE');
        out.log = globalThis.__L143;
        globalThis.__STAT143 = function () {
          return { upd: c.upd, gate: c.gate, gate0: c.gate0, gate1: c.gate1,
                   rd: c.rd, bcb: c.bcb, vals: samples.slice(0, 10),
                   rdSocks: rdSock.slice(0, 8) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L143;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain143 = function () {
      var a = globalThis.__L143 || [];
      globalThis.__L143 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT143 ? globalThis.__STAT143() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
