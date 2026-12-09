// 阶段135：挂到真正的发送循环 —— CheckSendMsgWindow 里有两处 MoveNext
//
// probe134 全部零命中的原因（教训）：
//   我在 0x16D5C18 / 0x16D5D7E / 0x16D5D83 挂了三点，地址都确实是指令边界，
//   但执行次数全为 0。原因是 CheckSendMsgWindow(0x16D5740) 内有【两处】MoveNext：
//     0x16D560E  call Dictionary.Enumerator.MoveNext   ← 真正遍历缓存的循环
//     0x16D5D7E  call Dictionary.Enumerator.MoveNext   ← 另一个分支（未走到）
//   我挂的是后者，而实际执行的是前者。
//   => 「地址正确」不等于「被执行」，必须用 find-call 把同一 callee 的所有调用点找全。
//
// 真正的发送循环结构（静态，0x16D55F8~0x16D56AA）：
//   0x16D5600  mov rdx,[rip+...]         枚举器类型信息
//   0x16D5607  lea rcx,[rbp+0xa0]        ★ 枚举器 this（栈上）
//   0x16D560E  call MoveNext
//   0x16D5613  test al,al
//   0x16D5615  je 0x16D56AA              ★ al==0（没有更多条目）-> 退出循环
//   0x16D561B~ 取当前条目字段
//   循环体继续，最终应调用 SendGameRawDataWithSeqId
//
// 本探针挂 2 点（相距 0xA5 字节）：
//   MOVE  0x16D560E  真正的 MoveNext
//   MEXIT 0x16D5615  循环退出判定（读 al）
(function () {
  function apply(exportsObj) {
    exportsObj.arm135 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L135 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L135.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { move: 0, hasEntry: 0, empty: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D560E), {
            onEnter: function () {
              c.move++;
              if (c.move <= 10) L({ k: 'MOVE', n: c.move, tid: tid(),
                this_ptr: this.context.rcx.toString() });
            }
          });
          L({ k: 'arm', n: '真正MoveNext@0x16D560E' });
        } catch (e) { L({ k: 'arm-fail', n: 'move', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D5615), {
            onEnter: function () {
              var al = this.context.rax.toInt32() & 0xff;
              if (al !== 0) c.hasEntry++; else c.empty++;
              if ((c.hasEntry + c.empty) <= 10) L({ k: 'MOVE-RET', al: al,
                hasEntry: (al !== 0), tid: tid() });
            }
          });
          L({ k: 'arm', n: '循环退出判定@0x16D5615' });
        } catch (e) { L({ k: 'arm-fail', n: 'mexit', e: '' + e }); }

        out.ok = true;
        out.note = 'armed135(真正的发送循环)';
        out.log = globalThis.__L135;
        globalThis.__STAT135 = function () {
          return { move: c.move, hasEntry: c.hasEntry, empty: c.empty };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L135;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain135 = function () {
      var a = globalThis.__L135 || [];
      globalThis.__L135 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT135 ? globalThis.__STAT135() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
