// 阶段136：patch m_bNetConnectSuccess 判定 —— 验证闸三并尝试打通
//
// 【闸三根因锁定】probe133/135 与静态反汇编交叉确认：
//
//   CheckSendMsgWindow(0x16D5740) 开头：
//     0x16D5846  call 0xD460E0                    取 NetworkUtils 单例
//     0x16D585E  call 0xF06040                    GetOrCreate<NetworkUtilContext>
//     0x16D586C  cmp byte ptr [rax + 0x2c], 0     ★ m_bNetConnectSuccess
//     0x16D5870  je 0x16D5F1E                     ★ ==0 -> 跳到函数尾声 ret
//     0x16D5876  ...                              才进入缓存遍历 + 真正发送
//   而 0x16D5F1E 就是函数收尾（movaps 恢复 + pop + ret），不发送任何东西。
//
//   这与 probe126 读到的 b2C_netConnectSuccess = 0 完全吻合。
//   全模块扫描 [reg+0x2c] 写 1 的指令只有 8 处全是 [rsp+0x2c]（栈），
//   说明本客户端里该标志从不由直接立即数写入 —— 它该由服务端握手成功后驱动。
//
// 本探针做两件事（严格可控）：
//   1. 观测：读 0x16D586C 处的 +0x2C 实际值（对照 probe126）
//   2. 修复：把 je 分支改成强制 fallthrough（跳过 0x16D5870 的跳转），
//      即无论标志如何都进入真正的发送逻辑。
//      WOR_FIX_NCS=0 时只观测不改。
//
// 若修复后服务端立刻收到字节 -> 闸三确认为最后一环，握手协议方向正确。
// 只挂 1 点：0x16D5870（je 指令）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm136 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L136 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L136.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var c = { hit: 0, forced: 0, flag0: 0, flag1: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D5870), {
            onEnter: function () {
              c.hit++;
              // 读判定源：[rax+0x2c]
              var flag = -1;
              try {
                var p = this.context.rax;
                if (!p.isNull()) flag = p.add(0x2c).readU8();
              } catch (e) { flag = -2; }
              if (flag === 0) c.flag0++; else if (flag === 1) c.flag1++;

              if (c.hit <= 8) L({ k: 'NCS-CHECK', n: c.hit, flag: flag, tid: tid(), fix: FIX });

              if (FIX) {
                // 强制不走 je：把 rip 设为 je 的下一条指令（0x16D5876）
                this.context.rip = A(0x16D5876);
                c.forced++;
              }
            }
          });
          L({ k: 'arm', n: 'm_bNetConnectSuccess判定@0x16D5870', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'ncs', e: '' + e }); }

        out.ok = true;
        out.note = 'armed136 ' + (FIX ? 'FORCE-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L136;
        globalThis.__STAT136 = function () {
          return { hit: c.hit, forced: c.forced, flag0: c.flag0, flag1: c.flag1 };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L136;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain136 = function () {
      var a = globalThis.__L136 || [];
      globalThis.__L136 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT136 ? globalThis.__STAT136() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
