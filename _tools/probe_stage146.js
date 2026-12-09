// 阶段146：Update 状态机实测 —— 游戏服 socket 的 SocketStateInner 到底走到哪一档
//
// 权威枚举（dump.cs TypeDefIndex 9367）：
//   SocketStateInner: Init=0, Connecting=1, Connected=2, Broken=3, Disconnected=4
//   SocketBase 布局：+0x14 _SocketStateInner, +0x48 _bConnectFailed, +0x49 _bRecvFailed,
//                    +0x4A _bSendFailed, +0x4E m_bEnableBlockRead
//
// probe145 硬数据：
//   u0      = 3856   Update 被调 3856 次
//   u0qA0   = 3856   _lReturnMsg(0xA0) 每次都不为 null   ← 队列是好的
//   q0a0    = 0      却从未到达 0x21FDCA4
//   socks   = 2 个不同对象（登录服 + 游戏服）
//
// 静态控制流（dis_pe 直读）：
//   0x21FD95B  lea rax,[rdi+0x14]        _SocketStateInner 地址
//   0x21FD963  mov ecx,[rax]
//   0x21FD965  sub ecx,1
//   0x21FD968  je  0x21FE06B              state==2 -> Connected 分支
//   0x21FD96E  sub ecx,1
//   0x21FD971  je  0x21FD97B              state==3 -> Broken 分支
//   0x21FD973  sub ecx,1
//   0x21FD976  jmp 0x21FE556             其他 -> 直接跳过 readData 段
//
// 结论方向：Update 的两个对象里，游戏服那个如果 state != 2，就永远走不到 readData。
//
// 本探针挂 3 点（同一函数，间距 >0x60）：
//   ST 0x21FD963  mov ecx,[rax]         读 _SocketStateInner 实时值
//   C2 0x21FE06B  Connected 分支入口     确认 state==2 命中次数
//   BR 0x21FD971  Broken 分支入口        确认 state==3 命中次数
(function () {
  function apply(exportsObj) {
    exportsObj.arm146 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L146 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L146.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var i32 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readS32(); } catch (e) {}
        return -999999;
      };

      var ga = null;
      var c = { st: 0, c2: 0, br: 0 };
      var hist = {};          // state 值 -> 次数
      var perSock = [];       // [{sock, state}]

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① 状态读取点：0x21FD963 处 rax = &self->_SocketStateInner
        try {
          Interceptor.attach(A(0x21FD963), {
            onEnter: function () {
              c.st++;
              var pState = this.context.rax;
              var v = -1;
              try { if (!pState.isNull()) v = pState.readS32(); } catch (e) { v = -2; }
              hist[v] = (hist[v] || 0) + 1;
              // 反推 self：pState = self + 0x14
              var self = null;
              try { self = pState.sub(0x14); } catch (e) {}
              if (self && perSock.length < 10) {
                var sk = 0;
                try { sk = self.toInt32(); } catch (e) {}
                var found = null;
                for (var i = 0; i < perSock.length; i++) {
                  if (perSock[i].sock === sk) { found = perSock[i]; break; }
                }
                if (!found) {
                  perSock.push({ sock: sk, state: v,
                                 cf: u8(self, 0x48), rf: u8(self, 0x49),
                                 sf: u8(self, 0x4a), br: u8(self, 0x4e),
                                 h78: u8(self, 0x78) >= 0,
                                 has88: u8(self, 0x88) >= 0 });
                } else if (found.state !== v) {
                  found.state = v;
                  found.changed = (found.changed || 0) + 1;
                }
              }
              if (c.st <= 10) {
                L({ k: 'STATE', n: c.st, state: v,
                  name: ({ 0: 'Init', 1: 'Connecting', 2: 'Connected', 3: 'Broken',
                           4: 'Disconnected' })[v] || '?',
                  tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'ST@0x21FD963 (_SocketStateInner)' });
        } catch (e) { L({ k: 'arm-fail', n: 'st', e: '' + e }); }

        // ② Connected 分支
        try {
          Interceptor.attach(A(0x21FE06B), {
            onEnter: function () {
              c.c2++;
              if (c.c2 <= 4) L({ k: 'CONNECTED-BRANCH', n: c.c2, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'C2@0x21FE06B' });
        } catch (e) { L({ k: 'arm-fail', n: 'c2', e: '' + e }); }

        // ③ Broken 分支
        try {
          Interceptor.attach(A(0x21FD971), {
            onEnter: function () {
              c.br++;
              if (c.br <= 4) L({ k: 'BROKEN-BRANCH', n: c.br, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'BR@0x21FD971' });
        } catch (e) { L({ k: 'arm-fail', n: 'br', e: '' + e }); }

        out.ok = true;
        out.note = 'armed146(Update状态机)';
        out.log = globalThis.__L146;
        globalThis.__STAT146 = function () {
          return { st: c.st, c2: c.c2, br: c.br, hist: hist,
                   socks: perSock.slice(0, 10) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L146;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain146 = function () {
      var a = globalThis.__L146 || [];
      globalThis.__L146 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT146 ? globalThis.__STAT146() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
