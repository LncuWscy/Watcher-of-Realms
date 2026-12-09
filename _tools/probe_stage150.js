// 阶段150：握手帧被读入后是否被正确解析并分派
//
// probe149（突破）：
//   fixed=1        游戏服 socket 的 m_bEnableBlockRead 0 -> 1（内存改写，可逆）
//   dlv = 22       交付次数 3 -> 22
//   bytes = 37     每次交付 37 字节 —— 正好是 Net_Connect_SC 的完整帧长
//                   （服务端日志：明文27B 帧37B frame=02 00 00 25 ...）
//   dlvSocks = [登录服, 游戏服] 两个 socket 都在交付
//
//   => 握手帧**确实已经读进客户端**，旧的"客户端一个字节都读不到"结论被推翻。
//
//   遗留现象：4106 连接每 ~11.6s 被重建一次（peer closed -> CONN）。
//   说明读完握手后客户端主动断开 —— 通常意味着「帧解析失败 -> 判定连接异常 -> 重连」。
//
// 本探针要回答的唯一问题：这 37 字节进来后，receiveCallback_imp 里
//   ① 有没有通过帧头校验
//   ② 解出的 msgid 是多少（期望 10002 = Cmd_Net_Connect_SC）
//   ③ 有没有走到 ReturnMsg 入队 / 分派
//
// receiveCallback_imp(0x21FEE10) 参数（dump.cs 权威签名）：
//   rcx = this (NetTcpSocket)
//   rdx = asyncReceive (IAsyncResult)
//   r8d = nRetLen                      ★ 本次读到的字节数
//   r9  = callbackSocket
//   栈  = recvBuffer, callbackLifecycleVersion
//
// 挂 2 点（相距 0x1E0，安全）：
//   ENT  0x21FEE10  入口：记录 nRetLen + 该 socket 的 blockRead / state
//   MSG  0x21FF02F  帧解析后的分支点（probe142 曾挂此处，测得 brch=3）
//
// 同时把「强制同步读」保留（fix 默认开），否则读循环根本不跑，无从观测。
(function () {
  function apply(exportsObj) {
    exportsObj.arm150 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L150 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L150.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var i32 = function (v) { try { return v.toInt32(); } catch (e) { return -999999; } };
      var FIX = !(fixMode === false || fixMode === 'false' || fixMode === 0 || fixMode === '0');

      var ga = null;
      var c = { fix: 0, ent: 0, msg: 0 };
      var histLen = {};
      var sockInfo = [];   // {sock, len, blockRead, state}
      var msgs = [];       // 解析点的 [r13d, [rcx+rax*4]] 前几个

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① 强制同步读（与 probe149 同点同做法；149 关掉时这里兜底）
        try {
          Interceptor.attach(A(0x21FD985), {
            onEnter: function () {
              var self = this.context.rdi;
              var v = u8(self, 0x4e);
              if (FIX && v === 0) {
                try { self.add(0x4e).writeU8(1); c.fix++; } catch (e) {}
              }
            }
          });
          L({ k: 'arm', n: 'FIX@0x21FD985', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'fix', e: '' + e }); }

        // ② receiveCallback_imp 入口：字节数 + socket 状态
        try {
          Interceptor.attach(A(0x21FEE10), {
            onEnter: function () {
              c.ent++;
              var n = i32(this.context.r8);
              histLen[n] = (histLen[n] || 0) + 1;
              var self = this.context.rcx;
              var sk = i32(self);
              if (sockInfo.length < 12) {
                var dup = false;
                for (var i = 0; i < sockInfo.length; i++) {
                  if (sockInfo[i].sock === sk) { sockInfo[i].n++; dup = true; break; }
                }
                if (!dup) {
                  sockInfo.push({ sock: sk, n: 1, len: n,
                                  blockRead: u8(self, 0x4e),
                                  state: i32(self.add(0x14)),
                                  recvFail: u8(self, 0x49) });
                }
              }
              if (c.ent <= 14) {
                L({ k: 'ENT', n: c.ent, len: n,
                  sockHex: '0x' + (sk >>> 0).toString(16),
                  blockRead: u8(self, 0x4e),
                  state: i32(self.add(0x14)),
                  recvFail: u8(self, 0x49), tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'ENT@0x21FEE10' });
        } catch (e) { L({ k: 'arm-fail', n: 'ent', e: '' + e }); }

        // ③ 帧解析分支点：读 r13d（msgid 候选）与 [rcx+rax*4]
        try {
          Interceptor.attach(A(0x21FF02F), {
            onEnter: function () {
              c.msg++;
              var r13 = i32(this.context.r13);
              var slot = -1;
              try {
                var rcx = this.context.rcx;
                var rax = i32(this.context.rax);
                if (rcx && !rcx.isNull() && rax >= 0 && rax < 64) {
                  slot = rcx.add(rax * 4).readS32();
                }
              } catch (e) {}
              if (msgs.length < 12) msgs.push({ msgid: r13, slot: slot });
              if (c.msg <= 12) {
                L({ k: 'PARSE', n: c.msg, msgid: r13, slot: slot, tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'PARSE@0x21FF02F' });
        } catch (e) { L({ k: 'arm-fail', n: 'msg', e: '' + e }); }

        out.ok = true;
        out.note = 'armed150(握手解析) ' + (FIX ? 'FIX-ON' : 'OBSERVE');
        out.log = globalThis.__L150;
        globalThis.__STAT150 = function () {
          return { fix: c.fix, ent: c.ent, msg: c.msg,
                   lens: histLen, socks: sockInfo.slice(0, 12), msgs: msgs.slice(0, 12) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L150;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain150 = function () {
      var a = globalThis.__L150 || [];
      globalThis.__L150 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT150 ? globalThis.__STAT150() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
