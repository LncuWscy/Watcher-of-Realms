// 阶段30：抓崩溃瞬间的真实指令地址（不靠栈，靠 VEHH + 最后执行记录）
//
// 已排除（本轮实测，勿重复）：
//   * 0x21FF5AF / 0x21FF939 / 0x21FFF69 三处「错误码写入栈数组」—— 零命中，未执行
//   * 0x21FF3FF 分配分支 / 0x21FF363 容量比较 —— 零命中
//   * 0x294EE30 / 0x1CCEFF0 / 0x17ED9A0 / 0x2E51430 —— 零命中
//   * 帧复制 Array.Copy 参数正常（srcLen=139264 srcOff=4 dstLen=256 dstOff=0
//     count=113/33，均无溢出）
//
// 仍然成立的边界：
//   1.84s 发出 GetBulletin_SC（帧37B）
//   2.09s Array.Copy count=33 完成（8号负载被拷进 256B 池缓冲）
//   3.4~3.7s 进程退出，异常码 0xc0000374（堆损坏，延迟检测）
//
// 结论：崩溃发生在「拷贝完成之后、Unpack 之前」的某处。这段里目前只确认过
//   Marshal.AllocHGlobal(0x21FF4A1) / Marshal.Copy(0x21FF4E2, 0x21FF599)
//   BufferPool.GetBuffer(0x117F960)
//   DeflateStream 解压委托(0x1D77800)
//
// 本探针：
//   1) 用 SetUnhandledExceptionFilter 思路——改用 Interceptor 挂 KiUserExceptionDispatcher
//      的第一个分支点，记录异常码与 RIP；
//   2) 对上面几个可疑函数打点，看谁最后被调用。
//   只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm30 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L30 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L30.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };
        var tag = function (p) {
          try { return 'GA+0x' + p.sub(ga.base).toInt32().toString(16); } catch (e) { return '?'; }
        };

        // ---- 1) 可疑函数打点（只记录调用与返回）----
        var points = [
          [0x117F960, 'BufferPool.GetBuffer'],
          [0x117FCD0, 'BufferPool.ReleaseBufferToPool'],
          [0x22D52B0, 'Marshal.AllocHGlobal'],
          [0x22D53C0, 'Marshal.Copy(a)'],
          [0x22D5560, 'Marshal.Copy(b)'],
          [0x1D77800, 'Deflate.Invoke'],
          [0x220F040, 'PackUtil.DecodeMsgBody'],
          [0x21F9840, 'TryCommitReturnMessageIfCurrent'],
          [0x21F95D0, 'MarkReceiveFailedIfCurrent']
        ];
        points.forEach(function (p) {
          try {
            Interceptor.attach(A(p[0]), {
              onEnter: function () { L({ k: 'IN', n: p[1], from: tag(this.returnAddress) }); },
              onLeave: function () { L({ k: 'OUT', n: p[1] }); }
            });
            L({ k: 'arm', n: p[1] });
          } catch (e) {
            L({ k: 'arm-fail', n: p[1], e: '' + e });
          }
        });

        // ---- 2) 异常派发：KiUserExceptionDispatcher 记录异常码与 RIP ----
        try {
          var pDisp = Module.getExportByName('ntdll.dll', 'KiUserExceptionDispatcher');
          Interceptor.attach(pDisp, {
            onEnter: function (args) {
              try {
                var er = args[0];              // EXCEPTION_RECORD*
                var code = er.add(0).readU32();
                var addr = er.add(0x10).readPointer();   // ExceptionAddress
                L({ k: 'EXC', code: '0x' + code.toString(16),
                    at: tag(addr), raw: addr.toString() });
              } catch (e) {
                L({ k: 'EXC-read-fail', e: '' + e });
              }
            }
          });
          L({ k: 'arm', n: 'KiUserExceptionDispatcher' });
        } catch (e) {
          L({ k: 'arm-fail', n: 'KiUserExceptionDispatcher', e: '' + e });
        }

        // ---- 3) 堆相关：ntdll 的 RtlReportFatalError 之类无法按名取，
        //        改挂 RtlRaiseException（可达但会被 SEH 吃掉，只作辅助） ----
        try {
          var pRaise = Module.getExportByName('ntdll.dll', 'RtlRaiseException');
          Interceptor.attach(pRaise, {
            onEnter: function (args) {
              try {
                var code = args[0].add(0).readU32();
                if (code === 0xc0000374 || (code >>> 0) === 0xc0000374) {
                  L({ k: 'HEAP_CORRUPT', code: '0x' + code.toString(16) });
                }
              } catch (e) {}
            }
          });
        } catch (e) {}

        out.ok = true;
        out.note = 'armed30';
        out.log = globalThis.__L30;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L30;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain30 = function () {
      var a = globalThis.__L30 || [];
      globalThis.__L30 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
