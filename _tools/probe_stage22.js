// 阶段22：定位 cmdId=8 崩溃的真实机理 —— 实测分派链每一层
//
// 静态已确证（Il2CppDumper script.json + dump.cs，均为原始字节元数据）：
//
//   0x21FCFF0  NetTcpSocket.HandleReturnMessage
//      0x21FD360  循环取 _lReturnMsgTemp([rdi+0xa8]) 队列项
//      0x21FD381  call 0x28E420        Queue<ReturnMsg>.Peek/Dequeue 内联
//      0x21FD3D0  call 0x8B0EE0        OnSdpMsgRetCallback.Invoke(ReturnMsg*)
//        → 这条委托内部才是 DisPatch.DisPatchSdpRet<LoginTcpSocket>(0x1CCEFF0)
//          0x1CCF111  mov rbx,[r14+0x30]   ; r14 = ReturnMsg*, +0x30 = datatime(ulong)
//          0x1CCF115  mov rbx,[rbx]        ; ← 把 ulong 当指针解引用
//        （注意：ReturnMsg.m_SdpWrapper 在 +0x38，不是 +0x30）
//
//   0x17ED9A0  MessageHandler<Cmd_Login_GetBulletin_SC>.HandleMessage  (Slot 4)
//      0x17EDA3C..0x17EDA5A  4×movups 拷 rbx[0..0x40] → 栈
//      0x17EDA5F  mov rax,[rsi+0x18] / [rax+0xc0] / [rcx] / call rax
//      0x17EDA84+ 第二次拷贝 + [r9+0x180] 虚调用 Slot 5
//      ※ 该函数体（0x17ED9A0..0x17EDAE9）内**没有**按 msgid 分支的代码，
//        它是泛型基类的实例，只处理一个 T。
//
// 本探针要回答的问题（用运行时可观测值，不靠推断）：
//   Q1 msgid=8 到达 HandleReturnMessage 时，drain 队列项是否是**合法** ReturnMsg？
//   Q2 进入 0x17ED9A0 时 rdx 指向 0x40 字节区域是否**可读**（是否越界）？
//   Q3 [rsi+0x18]→[+0xc0]→[0] 这条链上哪一层是空？
//   Q4 崩溃时 rip 落在哪个函数（与静态预测对照）？
//
// 全程只读，不写客户端内存。
(function () {
  function apply(exportsObj) {
    exportsObj.arm22 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L22 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L22.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };
        var rel = function (p) { try { return 'GA+0x' + p.sub(ga.base).toInt32().toString(16); } catch (e) { return '?'; } };

        // ---- Q1: HandleReturnMessage 取出队列项时的 ReturnMsg ----
        // 0x21FD386 之后 rax = 队列项源，[rbp+0xb0..] 是拷好的 ReturnMsg
        // 直接挂 0x21FD3C6（准备调用委托前一步）读 [rbp+0xb0] 起的 0x40 字节
        Interceptor.attach(A(0x21FD3C6), {
          onEnter: function () {
            try {
              var base = this.context.rbp.add(0xb0);
              var r = {};
              r.msgid   = base.add(0x00).readS32();
              r.rspcode = base.add(0x04).readS32();
              r.rspseq  = base.add(0x08).readU32();
              r.reqseq  = base.add(0x0C).readU32();
              // SdpString bt @0x10 (两个引用)，errorbt @0x20
              r.bt_p0   = base.add(0x10).readPointer().toString();
              r.bt_p1   = base.add(0x18).readPointer().toString();
              r.err_p0  = base.add(0x20).readPointer().toString();
              r.datatime = base.add(0x30).readU64().toString();
              r.wrapper = base.add(0x38).readPointer().toString();
              r.delegate_target = this.context.rcx.toString();
              L({ k: 'RETMSG-before-invoke', r: r });
            } catch (e) { L({ k: 'err-retmsg', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'HandleReturnMessage@invoke', rva: '0x21FD3C6' });

        // ---- DisPatch.DisPatchSdpRet 内部：取 m_SdpWrapper 的两步 ----
        // 0x1CCF111 mov rbx,[r14+0x30] / 0x1CCF115 mov rbx,[rbx]
        Interceptor.attach(A(0x1CCF115), {
          onEnter: function () {
            try {
              var r14 = this.context.r14;
              var a30 = r14.add(0x30).readPointer();
              var a38 = r14.add(0x38).readPointer();
              var u30 = r14.add(0x30).readU64();
              L({ k: 'DISPATCH-sdp', msgid: r14.readS32(),
                  datatime_u64: u30.toString(),
                  at30: a30.toString(), at38: a38.toString(),
                  at38_isNull: a38.isNull() });
            } catch (e) { L({ k: 'err-disp', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'DisPatchSdpRet@sdp', rva: '0x1CCF115' });

        // ---- Q2/Q3: 进入 0x17ED9A0 时逐字段验证 ----
        Interceptor.attach(A(0x17ED9A0), {
          onEnter: function (args) {
            var rbx = args[1];   // rdx = ReturnMsg 值(结构体按引用传？实测 rdx=指针)
            var rsi = args[2];   // r8  = method / 或 ref T
            var rdi = args[0];   // rcx = this
            var rec = { k: 'HANDLER-enter', this_: rdi.toString(),
                        rdx: rbx.toString(), r8: rsi.toString() };
            try { rec.msgid = rbx.readS32(); } catch (e) { rec.msgid = 'UNREADABLE'; }
            // 关键：rdx 指向的 0x40 字节是否可读（movups [rbx+0x30] 会读到这里）
            try {
              var b = new Uint8Array(rbx.readByteArray(0x48));
              var hx = '';
              for (var i = 0; i < b.length; i++) hx += ('0' + b[i].toString(16)).slice(-2);
              rec.rdx_readable = true;
              rec.rdx_hex = hx;
            } catch (e) { rec.rdx_readable = false; rec.readErr = '' + e; }
            try { rec.rsi_18 = rsi.add(0x18).readPointer().toString(); } catch (e) {}
            try {
              var p18 = rsi.add(0x18).readPointer();
              if (!p18.isNull()) rec.rsi18_c0 = p18.add(0xc0).readPointer().toString();
            } catch (e) {}
            L(rec);
          }
        });
        L({ k: 'arm', n: 'MessageHandler<GetBulletin_SC>.HandleMessage', rva: '0x17ED9A0' });

        out.ok = true;
        out.note = 'armed22';
        out.log = globalThis.__L22;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L22;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain22 = function () {
      var a = globalThis.__L22 || [];
      globalThis.__L22 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
