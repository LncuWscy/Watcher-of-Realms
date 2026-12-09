// 阶段91：HandleMessage 内部寄存器精确观测 —— 定位 initGame=0 的真实退出分支
//
// probe90 已证明 m_loginReceiveMessage 非 null（0x297302de2d0），
// 但 HandleMessage 仍 initGame=0。说明 rsi 不是 m_loginReceiveMessage，
// 或单例类型判断有误。
//
// 反汇编（HandleMessage 0xFD20A0）：
//   FD21DC  mov rcx,[rip+0x487610d]     ; 泛型上下文
//   FD21E3  call Singleton.get_Instance
//   FD21E8  mov rbx,rax                ; rbx = 单例
//   FD21F4  mov r14,[rax+0x10]         ; r14 = [单例+0x10]
//   FD21F8  mov rsi,[rax+0xf0]         ; rsi = [单例+0xf0]
//   FD2250  call Unpack
//   FD2255  test al,al
//   FD225D  test rsi,rsi / je 0xfd32b2
//
// 本探针 hook 0xFD21FF（r14/rsi 都已赋值后），读：
//   rax/rbx = 单例
//   r14 = [单例+0x10]
//   rsi = [单例+0xf0]
//   rdi = ReturnMsg*
//
// 同时 hook 退出点 0xFD32B2（异常退出 call 0x62f7d0）和 0xFD3282（正常返回），
// 判断执行流走哪条。
(function () {
  function apply(exportsObj) {
    exportsObj.arm91 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L91 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L91.push(o); return o; };

      var ga = null;
      var hit214 = 0, hitExit = 0, hitRet = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. 0xFD21FF：r14/rsi 赋值后，读单例 + 两字段
        try {
          Interceptor.attach(A(0xFD21FF), {
            onEnter: function () {
              hit214++;
              try {
                var rax = this.context.rax;
                var rbx = this.context.rbx;
                var r14 = this.context.r14;
                var rsi = this.context.rsi;
                var rdi = this.context.rdi;
                var rec = {
                  k: 'HM-REGS', n: hit214,
                  rax: rax.isNull() ? 'NULL' : rax.toString(),
                  rbx: rbx.isNull() ? 'NULL' : rbx.toString(),
                  r14: r14.isNull() ? 'NULL' : r14.toString(),
                  rsi: rsi.isNull() ? 'NULL' : rsi.toString(),
                  rdi: rdi.isNull() ? 'NULL' : rdi.toString()
                };
                // 读 ReturnMsg messageid（rdi+0）
                if (!rdi.isNull()) {
                  try { rec.msgid = rdi.readS32(); } catch (e) {}
                }
                if (hit214 <= 10) L(rec);
              } catch (e) { L({ k: 'reg-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'HM-REGS@0xFD21FF', rva: '0xfd21ff' });
        } catch (e) { L({ k: 'arm-fail', n: 'regs', e: '' + e }); }

        // 2. 异常退出点 0xFD32B2（call 0x62f7d0 = 抛异常）
        try {
          Interceptor.attach(A(0xFD32B2), {
            onEnter: function () {
              hitExit++;
              if (hitExit <= 10) L({ k: 'HM-EXIT-EXC', n: hitExit });
            }
          });
          L({ k: 'arm', n: '异常退出0xFD32B2', rva: '0xfd32b2' });
        } catch (e) { L({ k: 'arm-fail', n: 'exit-exc', e: '' + e }); }

        // 3. 正常返回点 0xFD3282
        try {
          Interceptor.attach(A(0xFD3282), {
            onEnter: function () {
              hitRet++;
              if (hitRet <= 10) L({ k: 'HM-RET', n: hitRet });
            }
          });
          L({ k: 'arm', n: '正常返回0xFD3282', rva: '0xfd3282' });
        } catch (e) { L({ k: 'arm-fail', n: 'ret', e: '' + e }); }

        out.ok = true;
        out.note = 'armed91';
        out.log = globalThis.__L91;
        globalThis.__STAT91 = function () {
          return { hit214: hit214, hitExit: hitExit, hitRet: hitRet };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L91;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain91 = function () {
      var a = globalThis.__L91 || [];
      globalThis.__L91 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT91 ? globalThis.__STAT91() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
