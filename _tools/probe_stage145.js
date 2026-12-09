// 阶段145：Update 主体入口处的队列状态 —— _lReturnMsg / _GameMsgRecvBuffer 是否就绪
//
// probe143/144 硬数据：
//   upd  = 3894   Update 被调 3894 次
//   j382 = 0      0x21FE382 从未执行
//   m502 = 0      0x21FE502 从未执行
//   e2a  = 0      0x21FEA2A 从未执行（说明连这两条路径都没走到）
//   gate = 0 / rd = 0
//
// 静态控制流（dis_pe 直读）：
//   0x21FD824  cmp qword[rdi+0x50],0 / je 0x21FD958     logOnError 委托空则跳过一段
//   0x21FDC9A  mov rax,[rdi+0xA0]                        _lReturnMsg
//   0x21FDCA1  test rax,rax
//   0x21FDCA4  je 0x21FEA2A                              ★ 队列 null -> 直接函数末尾
//   0x21FDCAA  mov r14d,[rax+0x20]                       Queue.Count
//   0x21FDC0F  test rcx,rcx / je 0x21FEA2A               ★ 另一条提前返回（[rbp+0x1d0]）
//
// 也就是说：只要 `_lReturnMsg`(0xA0) 为 null，Update 就在 0x21FDCA4 直接退出，
// 永远走不到 readData —— 与 probe143 的 gate=0 / rd=0 完全吻合。
//
// 本探针挂 3 点（同一函数，间距 >0x60）：
//   U0   0x21FD750  Update 入口       读 0xA0/0xA8/0x88/0x90/0x78/0x4E/0x98 全套字段
//   Q0A0 0x21FDCA4  _lReturnMsg null 判定点
//   Q0A8 0x21FE502  _lReturnMsgTemp 取用点（对照）
//
// 判定：
//   U0 有命中 & Q0A0 命中且 rax=null -> _lReturnMsg 没构造，读循环永不可达
//   Q0A0 命中且 rax 非空             -> 队列存在，问题在 Count==0 或更后面的闸
(function () {
  function apply(exportsObj) {
    exportsObj.arm145 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L145 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L145.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var u32 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU32(); } catch (e) {}
        return -1;
      };
      var pn = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readPointer(); } catch (e) {}
        return null;
      };
      var isnull = function (q) { return !q || q.isNull(); };

      var ga = null;
      var c = { u0: 0, u0qA0: 0, u0qA0null: 0, q0a0: 0, q0a0null: 0, q0a0cnt0: 0,
                q0a0cntNz: 0, q0a8: 0, q0a8null: 0 };
      var seenSock = [];
      var cnts = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① Update 入口
        try {
          Interceptor.attach(A(0x21FD750), {
            onEnter: function () {
              c.u0++;
              var self = this.context.rcx;
              var qa0 = pn(self, 0xa0);
              if (qa0 && !qa0.isNull()) c.u0qA0++; else c.u0qA0null++;
              if (c.u0 <= 5) {
                var sk = 0;
                try { sk = self.toInt32(); } catch (e) {}
                if (seenSock.indexOf(sk) < 0 && seenSock.length < 6) seenSock.push(sk);
                L({ k: 'U0', n: c.u0, self: self.isNull() ? 'NULL' : self.toString(),
                  sockHex: '0x' + (sk >>> 0).toString(16),
                  hasA0: (qa0 && !qa0.isNull()) ? 'y' : 'n',
                  cntA0: isnull(qa0) ? -1 : u32(qa0, 0x20),
                  hasA8: pn(self, 0xa8) ? 'y' : 'n',
                  has88: pn(self, 0x88) ? 'y' : 'n',
                  has90: pn(self, 0x90) ? 'y' : 'n',
                  has78: pn(self, 0x78) ? 'y' : 'n',
                  sendFail: u8(self, 0x4a), recvFail: u8(self, 0x49),
                  blockRead: u8(self, 0x4e), err: u8(self, 0x98),
                  closing: u8(self, 0xb4), closed: u8(self, 0xb5), tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'U0@0x21FD750' });
        } catch (e) { L({ k: 'arm-fail', n: 'u0', e: '' + e }); }

        // ② _lReturnMsg null 判定点
        try {
          Interceptor.attach(A(0x21FDCA4), {
            onEnter: function () {
              c.q0a0++;
              var self = this.context.rdi;
              var q = pn(self, 0xa0);
              if (isnull(q)) c.q0a0null++;
              else {
                var cnt = u32(q, 0x20);
                if (cnt === 0) c.q0a0cnt0++; else c.q0a0cntNz++;
                if (cnts.length < 10) cnts.push(cnt);
              }
              if (c.q0a0 <= 6) {
                L({ k: 'Q0A0', n: c.q0a0, q: isnull(q) ? 'NULL' : 'ok',
                  cnt: isnull(q) ? -1 : u32(q, 0x20), tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'Q0A0@0x21FDCA4 (_lReturnMsg)' });
        } catch (e) { L({ k: 'arm-fail', n: 'q0a0', e: '' + e }); }

        // ③ _lReturnMsgTemp 取用点
        try {
          Interceptor.attach(A(0x21FE502), {
            onEnter: function () {
              c.q0a8++;
              var self = this.context.rdi;
              var q = pn(self, 0xa8);
              if (isnull(q)) c.q0a8null++;
              if (c.q0a8 <= 4) {
                L({ k: 'Q0A8', n: c.q0a8, q: isnull(q) ? 'NULL' : 'ok',
                  cnt: isnull(q) ? -1 : u32(q, 0x20), tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'Q0A8@0x21FE502' });
        } catch (e) { L({ k: 'arm-fail', n: 'q0a8', e: '' + e }); }

        out.ok = true;
        out.note = 'armed145(Update队列就绪性)';
        out.log = globalThis.__L145;
        globalThis.__STAT145 = function () {
          return { u0: c.u0, u0qA0: c.u0qA0, u0qA0null: c.u0qA0null,
                   q0a0: c.q0a0, q0a0null: c.q0a0null, q0a0cnt0: c.q0a0cnt0,
                   q0a0cntNz: c.q0a0cntNz, q0a8: c.q0a8, q0a8null: c.q0a8null,
                   socks: seenSock.slice(0, 6), cnts: cnts.slice(0, 10) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L145;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain145 = function () {
      var a = globalThis.__L145 || [];
      globalThis.__L145 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT145 ? globalThis.__STAT145() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
