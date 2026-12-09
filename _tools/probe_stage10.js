// 阶段10 探针：纯观测，不改任何状态。
//   A. 网络层：connect / WSARecv / recv / WSASend / send —— 判定「读线程何时开始工作」
//      以及 WSARecv 是同步完成（ret=0）还是异步投递（ret=997 WSA_IO_PENDING）。
//   B. 状态机层：LoginUtility 全链路打时间戳；OnConnectLoginAuth 取 rspcode。
//   C. 权威状态位：在 0xD3C68D（LoginAuthCS 内写 m_bLoginAuth）抓 LoginUtilityContext 指针，
//      之后定时读 0x14(m_LoginTime) / 0x18 / 0x19 / 0x1A。
//
// 依据（反汇编实证，非推断）：
//   0xD3C688  movss [rbx+0x14], xmm0   -> m_LoginTime
//   0xD3C68D  mov word [rbx+0x18], 1   -> m_bLoginAuth=1, m_bLoginGetZone=1
//   0xD3C693  mov byte [rbx+0x1a], 0   -> m_bLoginCheckUpgrade=0
//   0xD3D16C  mov word [rbx+0x18], 0   -> 两个 bool 清零
//   0xD3D172  mov byte [rbx+0x1a], 1   -> m_bLoginCheckUpgrade=1（已发 CheckUpgrade）
(function () {
  function apply(exportsObj) {
    exportsObj.arm10 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L10 = [];
      globalThis.__CTX = null;
      globalThis.__PORT = {};
      globalThis.__LAST = {};
      var L = function (o) { o.t = Date.now() - T0; (globalThis.__L10).push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (rva) { return ga.base.add(rva); };

        // ---------- A. 网络层 ----------
        var ws = null;
        Process.enumerateModules().forEach(function (m) {
          if (!ws && /^ws2_32\.dll$/i.test(m.name)) ws = m;
        });
        var got = {};
        if (ws) {
          ws.enumerateExports().forEach(function (e) {
            if (/^(connect|WSARecv|recv|WSASend|send|WSAConnect)$/i.test(e.name)) got[e.name.toLowerCase()] = e.address;
          });
        }
        L({ k: 'ws2', found: Object.keys(got), mod: ws ? ws.name : null });

        // 端口归属：实时 getpeername，不建缓存表。
        // 实测句柄会被复用（同一个 0x208c 先连 127.0.0.1:58895 再连外网 :80），
        // 用缓存表会把端口记错；getpeername 每次取真实值。
        var gp = null;
        if (ws) {
          ws.enumerateExports().forEach(function (e) {
            if (/^getpeername$/i.test(e.name)) gp = e.address;
          });
        }
        var gpFn = gp ? new NativeFunction(gp, 'int', ['pointer', 'pointer', 'pointer']) : null;
        var portBuf = Memory.alloc(16);
        var portLen = Memory.alloc(4);
        function portOf(sockPtr) {
          if (!gpFn) return 0;
          try {
            portLen.writeS32(16);
            if (gpFn(sockPtr, portBuf, portLen) !== 0) return 0;
            if (portBuf.readU16() !== 2) return 0;
            return (portBuf.add(2).readU8() << 8) | portBuf.add(3).readU8();
          } catch (e) { return 0; }
        }
        // 只关心登录服与游戏服；其余（443/80 这类外部 SDK 重试）直接丢弃，
        // 否则它们每秒几十次的失败写会把 drain 通道堵死（实测堵 1.7 秒）。
        var WATCH = {};
        (function () {
          var ports = (globalThis.__WATCH_PORTS || '4000,4106');
          ports.split(',').forEach(function (p) { if (p) WATCH[parseInt(p, 10)] = 1; });
        })();
        function watched(p) { return !!WATCH[p]; }

        // recv(sock, buf, len, flags)：同步读。返回字节数，SOCKET_ERROR=-1。
        if (got['recv']) {
          Interceptor.attach(got['recv'], {
            onEnter: function (args) {
              this.s = args[0]; this.buf = args[1];
            },
            onLeave: function (ret) {
              var n = ret.toInt32();
              var port = portOf(this.s);
              if (!watched(port)) return;
              if (n > 0) {
                var hex = '';
                try {
                  var take = Math.min(n, 8);
                  var b = new Uint8Array(this.buf.readByteArray(take));
                  for (var i = 0; i < take; i++) hex += ('0' + b[i].toString(16)).slice(-2);
                } catch (e) { hex = 'e'; }
                L({ k: 'recv', port: port, n: n, hex: hex });
              } else {
                var key = 'recv:' + this.s.toString();
                var last = globalThis.__LAST[key] || 0;
                var t = Date.now();
                if (t - last > 1000) {          // 空转/出错按秒折叠，避免刷屏
                  globalThis.__LAST[key] = t;
                  L({ k: 'recv-none', port: port, v: n });
                }
              }
            }
          });
        }

        // WSARecv(sock, bufs, count, lpNumberOfBytesRecvd, lpFlags, ov, cb)
        //   ret=0   -> 同步完成，n 就是本次读到的字节
        //   ret=997 -> WSA_IO_PENDING，投递成功但数据未到，完成通知走 IOCP/回调
        // 这两者的区别正是「2-3 秒空档」的关键判据。
        if (got['wsarecv']) {
          Interceptor.attach(got['wsarecv'], {
            onEnter: function (args) {
              this.s = args[0]; this.bufs = args[1]; this.out = args[3];
              this.flags = args[4]; this.ov = args[5]; this.cb = args[6];
            },
            onLeave: function (ret) {
              var rc = ret.toInt32();
              var port = portOf(this.s);
              var n = 0;
              try { if (!this.out.isNull()) n = this.out.readU32(); } catch (e) {}
              var hex = '';
              if (n > 0) {
                try {
                  var base = this.bufs.readPointer();
                  var b = new Uint8Array(base.readByteArray(Math.min(n, 8)));
                  for (var i = 0; i < b.length; i++) hex += ('0' + b[i].toString(16)).slice(-2);
                } catch (e) { hex = 'e'; }
              }
              L({ k: 'wsarecv', port: port, rc: rc, n: n, hex: hex,
                  async: (!this.ov.isNull()),
                  cb: this.cb.isNull() ? 0 : 1 });
            }
          });
        }

        // connect：登录服/游戏服全记；外部地址每个 (ip:port) 只记「首次开始 + 最终结果」，
        // 因为对外重试是每秒几十次，全记会把 drain 通道堵死（实测堵 1.7 秒，
        // 而正是这 1.7 秒的观测盲区盖住了本次要抓的东西）。
        if (got['connect']) {
          Interceptor.attach(got['connect'], {
            onEnter: function (args) {
              try {
                var sa = args[1];
                var fam = sa.readU16();
                var port = (sa.add(2).readU8() << 8) | sa.add(3).readU8();
                var ip = '-';
                if (fam === 2) {
                  var b = new Uint8Array(sa.add(4).readByteArray(4));
                  ip = b[0] + '.' + b[1] + '.' + b[2] + '.' + b[3];
                }
                this.addr = ip + ':' + port;
                this.port = port;
                this.s = args[0].toString();
                this.t0 = Date.now() - T0;
                if (watched(port)) {
                  L({ k: 'connect', addr: this.addr, sock: this.s });
                } else {
                  globalThis.__EXT = globalThis.__EXT || {};
                  if (!globalThis.__EXT[this.addr]) {
                    globalThis.__EXT[this.addr] = { n: 0, announced: false };
                  }
                  globalThis.__EXT[this.addr].n++;
                  this.tracked = true;
                }
              } catch (e) { L({ k: 'connect-err', e: '' + e }); }
            },
            onLeave: function (ret) {
              var v = ret.toInt32();
              if (watched(this.port)) {
                L({ k: 'connect-ret', addr: this.addr, v: v, dt: (Date.now() - T0) - this.t0 });
                return;
              }
              if (!this.tracked) return;
              var st = globalThis.__EXT[this.addr];
              var dt = (Date.now() - T0) - this.t0;
              // 只在「首次」或「本次耗时异常（>=300ms）」时上报：短失败不值钱，
              // 但一次阻塞几百毫秒以上的 connect 就会直接吃掉响应窗口。
              if (!st.announced || dt >= 300) {
                st.announced = true;
                L({ k: 'ext-connect', addr: this.addr, v: v, dt: dt, tries: st.n });
              }
            }
          });
        }

        // ---------- B. 状态机时间戳 ----------
        // InvokeAction(0x8A3230) 是 Action.Invoke 的通用实现，每 100ms 上百次，
        // 记它既淹日志又自己成为时序干扰源 —— 直接不挂。
        var SM = [
          ['ConnectServer',    0xD3BE70],
          ['SocketOnConncet',  0xD3C390],   // onEnter 取 bl = bSuccess
          ['LoginAuthCS',      0xD3C500],
          ['OnConnectLoginAuth', 0xD3C710], // onEnter 取 rcx = rspcode（关键）
          ['LoginGetZoneCS',   0xD3C930],
          ['LoginGetBulletinCS', 0xD3CE70],
          ['OnLoginGetBulletin', 0xD3CF80], // onEnter 取 rcx = rspCode
          ['LoginCheckUpgradeCS', 0xD3D090],
          ['OnLoginCheckUpgrade', 0xD3D240],
          ['BulletinHandler',  0xFD3660],
          ['BulletinUnpack',   0x2E51430],
          ['CheckUpgradeUnpack', 0x2E4FC50],
          ['InitGameServer',   0xFD16E0]
        ];
        SM.forEach(function (it) {
          try {
            Interceptor.attach(A(it[1]), {
              onEnter: function (args) {
                // x64 上没有独立的 ctx.ecx，整数参数一律从 rcx 截取。
                if (it[0] === 'SocketOnConncet') {
                  L({ k: 'sm', n: it[0], arg: ctx.rcx.toInt32() & 0xff });
                } else if (it[0] === 'OnConnectLoginAuth' ||
                           it[0] === 'OnLoginGetBulletin') {
                  L({ k: 'sm', n: it[0], arg: ctx.rcx.toInt32() });
                } else {
                  L({ k: 'sm', n: it[0] });
                }
              }
            });
          } catch (e) { L({ k: 'sm-err', n: it[0], e: '' + e }); }
        });

        // ---------- C. 抓 LoginUtilityContext 指针 ----------
        // 0xF06040 是共享的 GlobalData.GetOrCreate<T>，LoginAuthCS / LoginCheckUpgradeCS /
        // LoginSocketOnConncet 三处都以 LoginUtilityContext 为 T 调用。仅当返回地址落在
        // LoginUtility 区间（0xD3BE70..0xD3D240）时才认这个返回值，避免记到别的 T 上。
        var LO = A(0xD3BE70), HI = A(0xD3D240);
        try {
          Interceptor.attach(A(0xF06040), {
            onLeave: function (ret) {
              var ra = this.returnAddress;
              if (ra.compare(LO) < 0 || ra.compare(HI) > 0) return;
              if (ret.isNull()) { L({ k: 'ctx', p: 'null' }); return; }
              if (globalThis.__CTX !== ret.toString()) {
                globalThis.__CTX = ret.toString();
                L({ k: 'ctx', p: globalThis.__CTX, src: 'GetOrCreate' });
              }
            }
          });
        } catch (e) { L({ k: 'ctx-err', e: '' + e }); }

        // 兜底：0xD3C68D 是 LoginAuthCS 内 "mov word [rbx+0x18], 1"，此刻 rbx 就是实例。
        try {
          Interceptor.attach(A(0xD3C68D), {
            onEnter: function () {
              if (globalThis.__CTX !== ctx.rbx.toString()) {
                globalThis.__CTX = ctx.rbx.toString();
                L({ k: 'ctx', p: globalThis.__CTX, src: 'LoginAuthCS' });
              }
            }
          });
        } catch (e) { L({ k: 'ctx-err', e: '' + e }); }

        // 定时快照。JS 线程上跑，不占目标线程。
        globalThis.__TICK = setInterval(function () {
          var p = globalThis.__CTX;
          if (!p) return;
          try {
            var b = ptr(p);
            var f = b.add(0x14).readFloat();
            var a = b.add(0x18).readU8();
            var g = b.add(0x19).readU8();
            var c = b.add(0x1A).readU8();
            var r = b.add(0x10).readU8();
            L({ k: 'st', ret: r, t_ms: f, auth: a, zone: g, up: c });
          } catch (e) {
            L({ k: 'st-err', e: '' + e });
            globalThis.__CTX = null;
          }
        }, 100);

        out.ok = true;
        out.note = 'armed10';
        out.log = globalThis.__L10;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L10;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain10 = function () {
      var all = globalThis.__L10 || [];
      globalThis.__L10 = [];
      return JSON.stringify({ log: all });
    };

    exportsObj.stop10 = function () {
      try { clearInterval(globalThis.__TICK); } catch (e) {}
      return JSON.stringify({ ok: true });
    };
  }

  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
