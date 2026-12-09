// 阶段85：分发链全链路打点 —— 定位第 2 个 SC 响应（CheckUpgrade_SC, msgid=6）
//         在「分发前」通用链路的哪一环断掉。
//
// 阶段49 已锁定：CheckUpgrade_SC 从未到达 HandleMessage 的 Unpack 后点（0xFD2255 零命中），
// 崩溃发生在 receiveCallback_imp 之后、Handler 之前的通用分发链。
//
// 本探针沿完整分发链在每环打点并读 ReturnMsg.messageid：
//   RECV-ENT   0x21FEE10  receiveCallback_imp 入口（第2参数 nRetLen）
//   COMMIT     0x21F9840  TryCommitReturnMessageIfCurrent 入队（r9=ReturnMsg*）
//   CONSUME    0x21FCFF0  HandleReturnMessage 出队消费（无参）
//   LOGIN-ONRECV 0xFCC330 LoginSocketOnRecv（rdx=ReturnMsg*）
//   DISPATCH   0x1CCEFF0  DisPatch.DisPatchSdpRet<T>（ecx=iMsgID, rdx=ReturnMsg*）
//   HANDLER-CU 0xFD20A0  Handler_Login_CheckUpgrade_SC.HandleMessage（rdx=ReturnMsg*）
//
// 同时捕获 ntdll!RtlRaiseException 的 0xc0000374（堆损坏），记录崩溃栈作为辅助证据。
// 全部只读观测，无修复动作。
//
// 判定：第 1 个 SC（Auth_SC, msgid=2）会走完全链；第 2 个 SC（CheckUpgrade_SC, msgid=6）
//       走到哪一环就断，崩溃前的最后一个事件即精确崩溃步骤。
(function () {
  function apply(exportsObj) {
    exportsObj.arm85 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L85 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0;
        o.s = (++seq);
        globalThis.__L85.push(o);
        return o;
      };

      var ga = null;
      var cnt = { recv: 0, commit: 0, consume: 0, login: 0, dispatch: 0, handlerCu: 0, crash: 0 };
      var msgByPoint = { commit: [], login: [], dispatch: [], handlerCu: [] };

      function rdMsgid(p) {
        try {
          if (!p || p.isNull()) return 'NULL';
          return p.readS32();
        } catch (e) { return 'ERR'; }
      }

      function tid() {
        try { return Process.getCurrentThreadId(); } catch (e) { return 0; }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. receiveCallback_imp 入口
        try {
          Interceptor.attach(A(0x21FEE10), {
            onEnter: function (args) {
              cnt.recv++;
              var rec = { k: 'RECV-ENT', n: cnt.recv };
              try { rec.nRetLen = args[1].toInt32(); } catch (e) { rec.nRetLen = '?'; }
              rec.thread = tid();
              L(rec);
            }
          });
          L({ k: 'arm', n: 'receiveCallback_imp', rva: '0x21fee10' });
        } catch (e) { L({ k: 'arm-fail', n: 'recv-ent', e: '' + e }); }

        // 2. TryCommitReturnMessageIfCurrent 入队提交（r9 = ReturnMsg*）
        //    阶段36 已实测验证 args[3](r9) 是 ReturnMsg*。
        try {
          Interceptor.attach(A(0x21F9840), {
            onEnter: function (args) {
              cnt.commit++;
              var m = args[3];
              var msgid = rdMsgid(m);
              msgByPoint.commit.push(msgid);
              var rec = { k: 'COMMIT', n: cnt.commit, msgid: msgid, ptr: m.isNull() ? 'NULL' : m.toString() };
              if (cnt.commit <= 8) L(rec);
            }
          });
          L({ k: 'arm', n: 'TryCommitReturnMessageIfCurrent', rva: '0x21f9840' });
        } catch (e) { L({ k: 'arm-fail', n: 'commit', e: '' + e }); }

        // 3. HandleReturnMessage 出队消费（无参，this=rcx）
        try {
          Interceptor.attach(A(0x21FCFF0), {
            onEnter: function () {
              cnt.consume++;
              var rec = { k: 'CONSUME', n: cnt.consume };
              if (cnt.consume <= 8) L(rec);
            }
          });
          L({ k: 'arm', n: 'HandleReturnMessage', rva: '0x21fcff0' });
        } catch (e) { L({ k: 'arm-fail', n: 'consume', e: '' + e }); }

        // 4. LoginSocketOnRecv（rdx = ReturnMsg*）
        try {
          Interceptor.attach(A(0xFCC330), {
            onEnter: function (args) {
              cnt.login++;
              var m = args[1];
              var msgid = rdMsgid(m);
              msgByPoint.login.push(msgid);
              var rec = { k: 'LOGIN-ONRECV', n: cnt.login, msgid: msgid };
              if (cnt.login <= 8) L(rec);
            }
          });
          L({ k: 'arm', n: 'LoginSocketOnRecv', rva: '0xfcc330' });
        } catch (e) { L({ k: 'arm-fail', n: 'login-onrecv', e: '' + e }); }

        // 5. DisPatch.DisPatchSdpRet<T>（ecx=iMsgID, rdx=ReturnMsg*）
        try {
          Interceptor.attach(A(0x1CCEFF0), {
            onEnter: function (args) {
              cnt.dispatch++;
              var iMsgID = args[0].toInt32();
              var m = args[1];
              var msgid = rdMsgid(m);
              msgByPoint.dispatch.push(msgid);
              var rec = { k: 'DISPATCH', n: cnt.dispatch, iMsgID: iMsgID, msgid: msgid };
              if (cnt.dispatch <= 8) L(rec);
            }
          });
          L({ k: 'arm', n: 'DisPatchSdpRet', rva: '0x1cceff0' });
        } catch (e) { L({ k: 'arm-fail', n: 'dispatch', e: '' + e }); }

        // 6. Handler_Login_CheckUpgrade_SC.HandleMessage（rdx = ReturnMsg*）
        try {
          Interceptor.attach(A(0xFD20A0), {
            onEnter: function (args) {
              cnt.handlerCu++;
              var m = args[1];
              var msgid = rdMsgid(m);
              msgByPoint.handlerCu.push(msgid);
              var rec = { k: 'HANDLER-CU', n: cnt.handlerCu, msgid: msgid };
              if (cnt.handlerCu <= 8) L(rec);
            }
          });
          L({ k: 'arm', n: 'Handler_Login_CheckUpgrade_SC.HandleMessage', rva: '0xfd20a0' });
        } catch (e) { L({ k: 'arm-fail', n: 'handler-cu', e: '' + e }); }

        // 7. 崩溃码捕获（堆损坏 0xc0000374）
        var ntdll = Process.getModuleByName('ntdll.dll');
        var rre = null;
        ntdll.enumerateExports().forEach(function (e) {
          if (e.name === 'RtlRaiseException') rre = e.address;
        });
        if (rre) {
          Interceptor.attach(rre, {
            onEnter: function (args) {
              try {
                var code = args[0].readU32();
                if (code !== 0xc0000374) return;
                cnt.crash++;
                var frames = [];
                try {
                  frames = Thread.backtrace(this.context, Backtracer.FUZZY).slice(0, 20)
                    .map(function (f) {
                      try {
                        var m = Process.findModuleByAddress(f);
                        return m ? m.name + '+0x' + f.sub(m.base).toInt32().toString(16) : f.toString();
                      } catch (e) { return '?'; }
                    });
                } catch (e) {}
                L({ k: 'CRASH', code: '0xc0000374', n: cnt.crash, bt: frames });
              } catch (e) { L({ k: 'crash-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'RtlRaiseException(0xc0000374)' });
        } else {
          L({ k: 'arm-fail', n: 'RtlRaiseException 未找到' });
        }

        out.ok = true;
        out.note = 'armed85';
        out.log = globalThis.__L85;
        globalThis.__STAT85 = function () {
          return {
            cnt: cnt,
            msgByPoint: msgByPoint
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L85;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain85 = function () {
      var a = globalThis.__L85 || [];
      globalThis.__L85 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT85 ? globalThis.__STAT85() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
