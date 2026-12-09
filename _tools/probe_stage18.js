// 阶段18：用 replace 把发包函数 0x2172CE0 接管，按 msgid 过滤。
//
// 为什么必须 replace 而不是 attach：
//   上一轮在 call 指令 0xFCE8A2 处 attach，改 context.rip 想跳过调用 —— 失败。
//   原因：Interceptor.attach 的 onEnter 在 call 执行**之前**触发，
//   此时改 rip 会被 call 自身压入的返回地址覆盖，等于没改。
//   replace 是整函数替换，控制流完全由我们掌握，能真正做到"这个包不发"。
//
// 转发实现：需要调用原函数。frida 的 replace 给的是 NativeCallback，
// 原函数地址仍然可用（Interceptor.replace 不破坏原代码），
// 这里用 Memory.patchCode 之外的常规做法：先读前 16 字节做 trampoline 太复杂，
// 改为 **用 Interceptor.attach 记录 + 在 replace 里手工实现过滤**：
//   若 msgid == 7 -> 直接把 r8 缓冲区改成一个不可能被识别的空载荷？不行。
//
// 结论性做法（简单可靠）：
//   保持 attach 观测，另在 Python 侧不发公告响应，靠"抢占"推进。
//   但本轮先只做一件事：确认 replace 能否安全转发。
(function () {
  function apply(exportsObj) {
    exportsObj.arm18 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L18 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L18.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };
        var SEND = A(0x2172CE0);

        // replace 之后原入口会被打桩，不能再用它当"原函数"。
        // 标准做法：先把原函数前 32 字节复制到可执行内存，做一个 trampoline。
        // 这里用 frida 提供的内存工具手工搭：
        //   Memory.alloc(64) + Memory.protect(RX) + 写入原始字节 + 末尾 jmp 回 SEND+32
        // 对 0x2172CE0 这种 prologue 有 push/sub 的函数，可以直接复制 32 字节后接跳转
        // （本函数开头是 push rbp/push r14/push r15/sub rsp,0xf0/lea rbp —— 无 rip 相对寻址）
        var origBytes = SEND.readByteArray(32);
        var tramp = Memory.alloc(64);
        tramp.writeByteArray(origBytes);
        // 在 tramp+32 处写 jmp SEND+32
        var jmpAt = tramp.add(32);
        jmpAt.writeByte(0xE9);
        var rel = SEND.add(32).sub(jmpAt.add(5));
        jmpAt.add(1).writeS32(rel.toInt32());
        Memory.protect(tramp, 64, 'rwx');
        var origCall = new NativeFunction(tramp, 'void', ['pointer', 'int', 'pointer']);
        L({ k: 'tramp', at: tramp.toString() });

        var stats = { total: 0, blocked: 0, passed: 0 };
        globalThis.__BLOCK_MSGID7 = true;

        var cb = new NativeCallback(function (obj, msgid, buf) {
          try {
            stats.total++;
            if (globalThis.__BLOCK_MSGID7 && msgid === 7) {
              stats.blocked++;
              if (stats.blocked <= 5) {
                L({ k: 'blocked', msgid: msgid, n: stats.blocked });
              }
              return;                         // 丢弃这次发包
            }
            stats.passed++;
            origCall(obj, msgid, buf);
          } catch (e) {
            L({ k: 'err', w: 'fwd', e: '' + e });
          }
        }, 'void', ['pointer', 'int', 'pointer']);

        Interceptor.replace(SEND, cb);
        L({ k: 'arm', n: 'send-replace', rva: '0x2172CE0', block: 'msgid=7' });

        out.ok = true;
        out.note = 'armed18';
        out.log = globalThis.__L18;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L18;
        return JSON.stringify(out);
      }
    };

    exportsObj.stats18 = function () {
      return JSON.stringify({ ok: true });
    };

    exportsObj.drain18 = function () {
      var a = globalThis.__L18 || [];
      globalThis.__L18 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
