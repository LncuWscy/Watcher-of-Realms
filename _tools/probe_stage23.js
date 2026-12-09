// 阶段23：把「msgid=8 到底死在哪一层」用运行时事实钉死。
//
// 阶段22 已得到两个硬事实：
//   1) 0x21FD3C6（HandleReturnMessage 调用委托前）只出现过 msgid=2；
//      msgid=8 一次都没有到过这里。
//   2) 0x1CCF115 处 r14 并不是 ReturnMsg*（msgid 读出 -548540432 = 结构错位），
//      说明我上一版探针把 DisPatchSdpRet 的入参寄存器认错了 —— 该点位读数作废。
//
// 阶段22 运行日志另外显示：
//   [Rsp] {"cmdId": 2, ...}           ← 只有 2
//   msgid = 8 的数据包确实被服务端发出了（2.054s GetBulletin_SC 帧37B）
//   4.606s 进程退出（崩溃）
//
// 所以现在要回答的是：
//   Q1 msgid=8 的响应是否到达了客户端接收侧？（hook NetRawdataUnpacker.UnPackRawData）
//   Q2 帧层长度校验（0x21F6B11 cmp ecx,ebx）对 msgid=8 是否通过？
//   Q3 若通过，RspProto.Unpack(0x294EE30) 是否被调用？
//   Q4 若没到 Unpack，崩溃就在帧层 → 与「msgid 分派」无关，旧结论彻底作废。
//
// 阶段22 的读数修正：不再使用 0x1CCF115（r14 语义未定）。
// 全程只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm23 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L23 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L23.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ---- Q1/Q2: 帧层入口 ----
        // NetRawdataUnpacker.UnPackRawData(rcx=buf, edx=offset, r8d=totalLen)
        Interceptor.attach(A(0x21F6A30), {
          onEnter: function (args) {
            try {
              var buf = args[0], off = args[1].toInt32(), len = args[2].toInt32();
              var rec = { k: 'FRAME-enter', buf: buf.toString(), off: off, len: len };
              // 帧头：前 4 字节 [02][3B len][AA ...]？按 frame() 的构造
              if (!buf.isNull() && len > 0 && len < 4096) {
                try {
                  var b = new Uint8Array(buf.add(off).readByteArray(Math.min(len, 24)));
                  var hx = '';
                  for (var i = 0; i < b.length; i++) hx += ('0' + b[i].toString(16)).slice(-2) + ' ';
                  rec.head = hx.trim();
                } catch (e) { rec.headErr = '' + e; }
              }
              L(rec);
            } catch (e) { L({ k: 'err-frame', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'NetRawdataUnpacker.UnPackRawData', rva: '0x21F6A30' });

        // ---- Q2: 帧长度校验分支 ----
        // 0x21F6B01 test ebx,ebx / 0x21F6B11 cmp ecx,ebx / jne 0x21F7306(丢弃)
        Interceptor.attach(A(0x21F6B11), {
          onEnter: function () {
            try {
              L({ k: 'FRAME-lencheck', declaredEBX: this.context.ebx.toInt32(),
                  fromHeadECX: this.context.ecx.toInt32() });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'frame len check', rva: '0x21F6B11' });

        // ---- Q3: RspProto.Unpack ----
        Interceptor.attach(A(0x294EE30), {
          onEnter: function (args) {
            this.self = args[0];
            try {
              L({ k: 'RSP-unpack-enter', self: args[0].toString() });
            } catch (e) {}
          },
          onLeave: function () {
            try {
              var s = this.self;
              if (!s.isNull()) {
                L({ k: 'RSP-unpack-done', cmdId: s.add(0).readU32(),
                    rspCode: s.add(0xc).readS32() });
              }
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'RspProto.Unpack', rva: '0x294EE30' });

        // ---- Q3b: GetBulletin_SC.Unpack（业务层，验证是否真的进过） ----
        Interceptor.attach(A(0x2E51430), {
          onEnter: function () { L({ k: 'BULLETIN-unpack-enter' }); },
          onLeave: function () { L({ k: 'BULLETIN-unpack-done' }); }
        });
        L({ k: 'arm', n: 'GetBulletin_SC.Unpack', rva: '0x2E51430' });

        // ---- Q4: 真实分派入口 DisPatchSdpRet<LoginTcpSocket> ----
        // 入参：(ecx=iMsgID, rdx=ReturnMsg*, r8=?)  —— 直接读 rdx 验证
        Interceptor.attach(A(0x1CCEFF0), {
          onEnter: function (args) {
            try {
              var m = args[1];
              var rec = { k: 'DISPATCH-enter', ecxMsgId: args[0].toInt32(),
                          rdx: m.toString() };
              if (!m.isNull()) {
                rec.msgid_at_rdx = m.readS32();
                rec.wrapper38 = m.add(0x38).readPointer().toString();
              }
              L(rec);
            } catch (e) { L({ k: 'err-dispatch', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'DisPatch.DisPatchSdpRet<LoginTcpSocket>', rva: '0x1CCEFF0' });

        // ---- 崩溃抛出点：RtlRaiseException，抓 ExceptionCode ----
        try {
          var ntdll = Process.getModuleByName('ntdll.dll');
          var pRtl = null;
          try { pRtl = Module.getExportByName('ntdll.dll', 'RtlRaiseException'); } catch (e) {}
          if (pRtl) {
            Interceptor.attach(pRtl, {
              onEnter: function (args) {
                try {
                  var er = args[0];
                  var code = er.add(0).readU32();
                  L({ k: 'EXCEPTION', code: '0x' + code.toString(16) });
                } catch (e) {}
              }
            });
            L({ k: 'arm', n: 'RtlRaiseException' });
          }
        } catch (e) {}

        out.ok = true;
        out.note = 'armed23';
        out.log = globalThis.__L23;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L23;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain23 = function () {
      var a = globalThis.__L23 || [];
      globalThis.__L23 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
