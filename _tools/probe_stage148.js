// 阶段148：Connected 分支的同步读路径实测
//
// 【阶段146/147 判读修正】
//   状态机真实分派（0x21FD963 起）：
//     mov ecx,[rdi+0x14]      ; state
//     sub ecx,1 / je 0x21FE06B  -> state==1 (Connecting)
//     sub ecx,1 / je 0x21FD97B  -> state==2 (Connected)   ★ 游戏服就在这一档
//     sub ecx,1 / jmp 0x21FE556 -> 其他（Init / Broken / Disconnected）
//   probe146 里把 0x21FE06B 标成 "Connected" 是错的，那是 Connecting 分支。
//   hist{2:3808} 与 br(0x21FD971)==3900 完全吻合 —— 游戏服 state 一直是 2。
//
// Connected 分支（0x21FD97B）静态结构（dis_pe 直读）：
//   0x21FD97B  cmp byte[rdi+0x49],0 ; jne 0x21FDC9A   _bRecvFailed!=0 -> 走错误清算
//   0x21FD985  cmp byte[rdi+0x4E],0 ; je  0x21FDC84   m_bEnableBlockRead==0 -> 走另一支
//   0x21FD9B6  call 0x2C97490                          lock(socketLocker)
//   0x21FD9BE  mov r14,[rdi+0x78]                      _Socket
//   0x21FD9C6  mov r15,[rdi+0x88]                      _GameMsgRecvBuffer
//   0x21FD9CD  mov ecx,[rdi+0xB8]                      _socketLifecycleVersion
//   0x21FDA82  test r15,r15 / je 0x21FE890             接收缓冲空 -> 异常出口
//   0x21FDA8B  mov r13,[r15+0x10]                      buffer 字节数组
//   0x21FDA8F  mov r12d,[r15+0x20]                     offset
//   0x21FDA93  mov edx,[r15+0x18]                      length?
//   0x21FDAFC  call 0x2896D70                          ★ Socket.Receive（同步阻塞读）
//   0x21FDB01  test eax,eax / jle 0x21FDB42            读不到就跳过
//   0x21FDB24  call 0x21FEE10                          ★ 读到 -> receiveCallback_imp
//
// 本探针挂 3 点（分开函数/远距，避开密集 hook）：
//   E4E  0x21FD985  cmp byte[rdi+0x4E]      m_bEnableBlockRead 实测值
//   RCV  0x21FDAFC  call Socket.Receive     同步读是否真被发起 + 返回值
//   IMP  0x21FDB24  call receiveCallback_imp 读到数据后是否交付
(function () {
  function apply(exportsObj) {
    exportsObj.arm148 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L148 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L148.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var ga = null;
      var c = { e4e: 0, e4e0: 0, e4e1: 0, rcv: 0, imp: 0 };
      var recvRets = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① m_bEnableBlockRead 判定
        try {
          Interceptor.attach(A(0x21FD985), {
            onEnter: function () {
              c.e4e++;
              var v = u8(this.context.rdi, 0x4e);
              if (v === 0) c.e4e0++; else if (v === 1) c.e4e1++;
              if (c.e4e <= 6) {
                L({ k: 'E4E', n: c.e4e, blockRead: v,
                  recvFail: u8(this.context.rdi, 0x49),
                  hasSock: u8(this.context.rdi, 0x78) >= 0 ? 'y' : 'n',
                  tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'E4E@0x21FD985 (m_bEnableBlockRead)' });
        } catch (e) { L({ k: 'arm-fail', n: 'e4e', e: '' + e }); }

        // ② 同步 Receive 调用点（读返回长度：在 0x21FDB01 读 eax）
        try {
          Interceptor.attach(A(0x21FDAFC), {
            onEnter: function () { c.rcv++; }
          });
          L({ k: 'arm', n: 'RCV@0x21FDAFC (Socket.Receive)' });
        } catch (e) { L({ k: 'arm-fail', n: 'rcv', e: '' + e }); }

        // ③ 读后交付
        try {
          Interceptor.attach(A(0x21FDB24), {
            onEnter: function () {
              c.imp++;
              var n = -1;
              try { n = this.context.r8.toInt32(); } catch (e) {}
              if (recvRets.length < 10) recvRets.push(n);
              if (c.imp <= 8) L({ k: 'DELIVER', n: c.imp, bytes: n, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'IMP@0x21FDB24 (receiveCallback_imp 调用)' });
        } catch (e) { L({ k: 'arm-fail', n: 'imp', e: '' + e }); }

        out.ok = true;
        out.note = 'armed148(同步读路径)';
        out.log = globalThis.__L148;
        globalThis.__STAT148 = function () {
          return { e4e: c.e4e, e4e0: c.e4e0, e4e1: c.e4e1, rcv: c.rcv, imp: c.imp,
                   bytes: recvRets.slice(0, 10) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L148;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain148 = function () {
      var a = globalThis.__L148 || [];
      globalThis.__L148 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT148 ? globalThis.__STAT148() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
