// 阶段144：Update 为何到不了 readData —— 精确定位提前返回的分支
//
// probe143 硬数据（单次实测）：
//   upd  = 3894   NetTcpSocket.Update 被调用了 3894 次
//   gate = 0      Update 内部 cmp byte[rdi+0x4E] 一次都没执行
//    rd  = 0      readData 一次都没被调用
//   bcb  = 3      receiveCallback_imp 只有登录服的 3 个包
//
// 静态控制流（dis_pe 直读，0x21FE380~0x21FE551）：
//   0x21FE379  jne 0x21FE98B      r13!=0 分支（错误处理）
//   0x21FE37F  cmp ebx,-1
//   0x21FE382  je  0x21FE556      ★ ebx==-1 直接跳过 readData 段
//   0x21FE38B  cmp dword[r15+rax*4],0x451
//   0x21FE502  mov rax,[rdi+0xA8]      _lReturnMsgTemp
//   0x21FE509  test rax,rax
//   0x21FE50C  je  0x21FEA2A           ★ 队列 null -> 直接函数末尾返回
//   0x21FE512  cmp dword[rax+0x20],0   ← Queue.Count
//   0x21FE546  cmp byte[rdi+0x4E],0    ← m_bEnableBlockRead 闸
//   0x21FE551  call readData
//
// 本探针挂 3 点，全部在 Update 内但间距 >0x60（0x21FE382 -> 0x21FE502 相距 0x180）：
//   J382  0x21FE382  cmp ebx,-1      读 ebx + r13/r14 + 0xA8 队列指针
//   M502  0x21FE502  mov rax,[rdi+0xA8]   读队列指针是否为空 + 长度
//   E2A   0x21FEA2A  Update 末尾（提前返回落点）
//
// 判定：
//   J382 命中而 M502 零命中 -> 在 0x21FE382 就被 ebx==-1 / 0x451 分流（走 0x21FE556 跳过读段）
//   M502 命中且 rax=null    -> _lReturnMsgTemp 未构造，读循环没有队列可用
//   E2A  命中               -> 确认走了 0x21FEA2A 这条提前返回
(function () {
  function apply(exportsObj) {
    exportsObj.arm144 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L144 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L144.push(o); return o;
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
      var i32 = function (v) { try { return v.toInt32(); } catch (e) { return -999999; } };

      var ga = null;
      var c = { j382: 0, ebxNeg1: 0, ebxOther: 0, m502: 0, qNull: 0, qNotNull: 0,
                e2a: 0, r13nz: 0 };
      var qcounts = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① 0x21FE382：cmp ebx,-1 之后，读 ebx 与关键寄存器
        try {
          Interceptor.attach(A(0x21FE382), {
            onEnter: function () {
              c.j382++;
              var ebx = i32(this.context.rbx);
              if (ebx === -1) c.ebxNeg1++; else c.ebxOther++;
              var r13 = this.context.r13;
              if (r13 && !r13.isNull()) c.r13nz++;
              if (c.j382 <= 6) {
                var self = this.context.rdi;
                L({ k: 'J382', n: c.j382, ebx: ebx,
                  r13: (r13 && !r13.isNull()) ? 'nz' : 'null',
                  r14: (this.context.r14 && !this.context.r14.isNull()) ? 'nz' : 'null',
                  qTemp: u32(self, 0xa8) === 0 ? 'null' : 'nonnull',
                  blockRead: u8(self, 0x4e), tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'J382@0x21FE382' });
        } catch (e) { L({ k: 'arm-fail', n: 'j382', e: '' + e }); }

        // ② 0x21FE502：_lReturnMsgTemp 取用点（t 是 0x21FE502 之后的 rax）
        try {
          Interceptor.attach(A(0x21FE502), {
            onEnter: function () {
              c.m502++;
              var self = this.context.rdi;
              var q = null, qn = 0, cnt = -1;
              try { q = self.add(0xa8).readPointer(); } catch (e) {}
              if (q && !q.isNull()) {
                c.qNotNull++;
                try { cnt = q.add(0x20).readU32(); } catch (e) {}
                if (qcounts.length < 10) qcounts.push(cnt);
              } else {
                c.qNull++;
              }
              if (c.m502 <= 8) {
                L({ k: 'M502', n: c.m502, q: (q && !q.isNull()) ? 'nonnull' : 'null',
                  qCount: cnt, blockRead: u8(self, 0x4e), tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'M502@0x21FE502 (_lReturnMsgTemp)' });
        } catch (e) { L({ k: 'arm-fail', n: 'm502', e: '' + e }); }

        // ③ 0x21FEA2A：Update 提前返回落点
        try {
          Interceptor.attach(A(0x21FEA2A), {
            onEnter: function () {
              c.e2a++;
              if (c.e2a <= 4) L({ k: 'EARLY-RET', n: c.e2a, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'E2A@0x21FEA2A (提前返回)' });
        } catch (e) { L({ k: 'arm-fail', n: 'e2a', e: '' + e }); }

        out.ok = true;
        out.note = 'armed144(Update提前返回定位)';
        out.log = globalThis.__L144;
        globalThis.__STAT144 = function () {
          return { j382: c.j382, ebxNeg1: c.ebxNeg1, ebxOther: c.ebxOther,
                   m502: c.m502, qNull: c.qNull, qNotNull: c.qNotNull,
                   e2a: c.e2a, r13nz: c.r13nz, qcounts: qcounts.slice(0, 10) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L144;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain144 = function () {
      var a = globalThis.__L144 || [];
      globalThis.__L144 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT144 ? globalThis.__STAT144() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
