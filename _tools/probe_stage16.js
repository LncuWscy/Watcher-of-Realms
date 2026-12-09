// 阶段16：在公告请求的真正发出点拦截，直接吞掉这次发包。
//
// 反汇编实证（公告发送链，栈帧 GA+0xfce8a7 定位）：
//   0xFCE887  mov rcx,[rip+0x485A03A]
//   0xFCE88E  mov [rsp+0x20],rcx
//   0xFCE893  xor r9d,r9d
//   0xFCE896  lea r8,[rbp+0x30]
//   0xFCE89A  mov edx, 7              ← msgid = 7（GetBulletin_CS）
//   0xFCE89F  mov rcx, rax
//   0xFCE8A2  call 0x182172CE0        ← 真正发包
//
// 战术：在 0xFCE8A2 处 hook，onEnter 把返回地址改成 0xFCE8A7，
// 让这次 call 直接「返回」而不执行 —— 包不会发出去，流程继续往下走。
// 这是最小侵入：不改函数体、不改数据、只跳过一次调用。
(function () {
  function apply(exportsObj) {
    exportsObj.arm16 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L16 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L16.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        var swallowed = 0;
        // 0xFCE8A2 是 call 指令（5 字节 E8 + rel32），下一条是 0xFCE8A7。
        // 在 call 的 onEnter 里把 context.rip 改成 0xFCE8A7 并置 rax=0，
        // 等价于让这个 call 立即返回。
        Interceptor.attach(A(0xFCE8A2), {
          onEnter: function () {
            try {
              swallowed++;
              this.context.rip = A(0xFCE8A7);
              // 返回值按 0 处理（调用点后续只做栈恢复）
              this.context.rax = ptr(0);
              L({ k: 'swallow', n: swallowed, msgid: 7 });
            } catch (e) { L({ k: 'err', w: 'swallow', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'bulletin-send', rva: '0xFCE8A2', skip_to: '0xFCE8A7' });

        // 同时在 LoginGetBulletinCS 打点，确认这条路是否被走到
        try {
          Interceptor.attach(A(0xD3CE70), {
            onEnter: function () { L({ k: 'LoginGetBulletinCS', hit: 1 }); }
          });
        } catch (e) {}

        out.ok = true;
        out.note = 'armed16';
        out.log = globalThis.__L16;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L16;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain16 = function () {
      var a = globalThis.__L16 || [];
      globalThis.__L16 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
