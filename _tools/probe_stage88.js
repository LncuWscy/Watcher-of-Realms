// 阶段88：观测 GameServerConfig.Init() —— 确认 m_loginReceiveMessage(0xf0) 是否被赋值
//
// 反汇编（GameServerConfig.Init 0x11D4D00）：
//   0x11D4D77  call Singleton.get_Instance  ; rbx = LoginServerInfo
//   0x11D4D89  [rdi+0x10] = rbx            ; m_loginServerInfo
//   0x11D4DDB  [rdi+0xf0] = rax            ; ★ m_loginReceiveMessage = 新实例
//
// 本探针 hook Init 入口和 0x11D4DE7（赋值后），确认：
//   1. Init 是否被调用
//   2. [0xf0] 赋值是否成功
//   3. 赋值后立即读回验证
(function () {
  function apply(exportsObj) {
    exportsObj.arm88 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L88 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L88.push(o); return o; };

      var ga = null;
      var initHit = 0, assignHit = 0;
      var lastF0 = '?';

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. Init 入口
        try {
          Interceptor.attach(A(0x11D4D00), {
            onEnter: function (args) {
              initHit++;
              var rec = { k: 'INIT-ENT', n: initHit, this_: args[0].toString() };
              if (initHit <= 5) L(rec);
            }
          });
          L({ k: 'arm', n: 'GameServerConfig.Init', rva: '0x11d4d00' });
        } catch (e) { L({ k: 'arm-fail', n: 'init', e: '' + e }); }

        // 2. 赋值后 0x11D4DE7（lea r8,[rdi+0xf0] 之后，mov [r8],rax 完成）
        try {
          Interceptor.attach(A(0x11D4DEE), {
            onEnter: function () {
              assignHit++;
              try {
                var rdi = this.context.rdi;
                var f0 = rdi.add(0xf0).readPointer();
                lastF0 = f0.isNull() ? 'NULL' : f0.toString();
                var rec = { k: 'INIT-ASSIGN', n: assignHit, f0: lastF0 };
                if (assignHit <= 5) L(rec);
              } catch (e) { L({ k: 'assign-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'Init赋值后0x11D4DEE', rva: '0x11d4dee' });
        } catch (e) { L({ k: 'arm-fail', n: 'assign', e: '' + e }); }

        out.ok = true;
        out.note = 'armed88';
        out.log = globalThis.__L88;
        globalThis.__STAT88 = function () {
          return { initHit: initHit, assignHit: assignHit, lastF0: lastF0 };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L88;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain88 = function () {
      var a = globalThis.__L88 || [];
      globalThis.__L88 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT88 ? globalThis.__STAT88() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
