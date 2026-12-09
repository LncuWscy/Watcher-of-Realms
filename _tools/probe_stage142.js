// 阶段142：帧解析模式位对比 —— 游戏服 socket 是否走不同的帧分支
//
// probe141 硬数据：
//   lorinv = 2（登录服 + 游戏服各注册一次接收委托）
//   rcv    = 0（receiveCallback 从未被触发）
//   => 接收已注册，但服务端发出的帧没有形成一次完整消息
//
// receiveCallback_imp(0x21FEE10) 头部（静态）：
//   0x21FEF19  test cl, cl / jne 0x22005CD     [r15+0xb4] 某标志
//   0x21FEF34  test cl, cl / jne 0x22005CD     [r15+0xb5] 某标志
//   0x21FEF43  jne 0x21FF02F                   r14 (socket 对象) 非空
//   0x21FEF9F  je  0x21FEFA9
//   0x21FEFA1  movzx eax, byte ptr [r14 + 0x4a]   ★ socket 模式位
//   0x21FEFA6  mov   byte ptr [rbp + 1], al
//   0x21FF02F  cmp  byte ptr [r14 + 0x4a], 0      ★ 同一模式位的再判定
//
// 本探针挂 2 点（相距 0x80 字节）：
//   RB4A  0x21FEFA1  读 [r14+0x4a]
//   BRCH  0x21FF02F  分支判定前再读一次
//
// 判定：
//   若登录服与游戏服读到不同的 [r14+0x4a] 值 -> 帧格式分支不同，需按值分别构造帧
//   若相同且都为 0 -> 帧格式一致，问题在帧内容本身
(function () {
  function apply(exportsObj) {
    exportsObj.arm142 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L142 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L142.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { rb4a: 0, brch: 0 };
      var modes = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x21FEFA1), {
            onEnter: function () {
              c.rb4a++;
              var r14 = this.context.r14;
              var v = -1;
              try { if (!r14.isNull()) v = r14.add(0x4a).readU8(); } catch (e) { v = -2; }
              if (modes.length < 12) modes.push(v);
              if (c.rb4a <= 12) L({ k: 'RB4A', n: c.rb4a, mode: v,
                sock: r14.isNull() ? 'NULL' : r14.toString(), tid: tid() });
            }
          });
          L({ k: 'arm', n: '模式位@0x21FEFA1' });
        } catch (e) { L({ k: 'arm-fail', n: 'rb4a', e: '' + e }); }

        try {
          Interceptor.attach(A(0x21FF02F), {
            onEnter: function () {
              c.brch++;
              var r14 = this.context.r14;
              var v = -1;
              try { if (!r14.isNull()) v = r14.add(0x4a).readU8(); } catch (e) { v = -2; }
              if (c.brch <= 12) L({ k: 'BRCH', n: c.brch, mode: v,
                sock: r14.isNull() ? 'NULL' : r14.toString(), tid: tid() });
            }
          });
          L({ k: 'arm', n: '分支判定@0x21FF02F' });
        } catch (e) { L({ k: 'arm-fail', n: 'brch', e: '' + e }); }

        out.ok = true;
        out.note = 'armed142(帧模式位)';
        out.log = globalThis.__L142;
        globalThis.__STAT142 = function () {
          return { rb4a: c.rb4a, brch: c.brch, modes: modes.slice(0, 12) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L142;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain142 = function () {
      var a = globalThis.__L142 || [];
      globalThis.__L142 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT142 ? globalThis.__STAT142() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
