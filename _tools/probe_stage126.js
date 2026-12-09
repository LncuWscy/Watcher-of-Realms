// 阶段126：不挂函数入口，只观测闸门 —— 修掉 probe125 的自伤
//
// probe125 教训：
//   esk=earlyRet（1542/1542），但两道闸门指令（0x16D6F2B / 0x16D6F5F）都零命中。
//   这两个闸门是**唯一**能跳到 0x16D6FD9 的路径，矛盾说明：把 hook 挂在函数入口
//   0x16D6E80（第一条 push rbx）会在这类「每帧高频调用（1500+ 次）」的函数上
//   严重破坏执行，闸门读数不可信。
//   => 高频函数只挂「判定点」，绝不挂入口。
//
// SendExchangeSessionKey (0x16D6E80) 关键闸门（静态反汇编确认）：
//   0x16D6F02  call 0xd460e0              取单例
//   0x16D6F07  test rax,rax / je 0x16D6FF6  单例空 -> 异常抛桩
//   0x16D6F2B  cmp byte [rax+0x1c],0       ★ 闸1: m_bStartReconnect
//   0x16D6F2F  jne 0x16D6FD9               重连中 -> 直接返回
//   0x16D6F5F  subss xmm0,[rbx+0x14]       当前时间 - 上次时间
//   0x16D6F64  comiss xmm0,[rbx+0x18]      ★ 闸2: 与间隔比
//   0x16D6F68  jbe 0x16D6FD9               未到间隔 -> 直接返回
//   0x16D6FA4  mov ecx,0x2717 (=10007)     真正要发的 msgid
//   0x16D6FA9  call 0x1CC68D0              SendGameData<Cmd_Net_Exchange_SessionKey_CS>
//
// 本探针只挂 2 个判定点（不挂任何函数入口）：
//   G1  0x16D6F2B  闸1 判定（读 +0x1C）
//   SEND 0x16D6FA4  真正发送前（ecx=0x2717）—— 命中即证明发包真的发生了
// 两点相距 0x79 字节，安全。
(function () {
  function apply(exportsObj) {
    exportsObj.arm126 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L126 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L126.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { g1: 0, send: 0 };
      var g1Samples = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 闸1：cmp byte [rax+0x1c], 0
        try {
          Interceptor.attach(A(0x16D6F2B), {
            onEnter: function () {
              c.g1++;
              if (g1Samples.length < 6) {
                var p = this.context.rax;
                var o = { k: 'G1', n: c.g1, rax: p.isNull() ? 'NULL' : p.toString() };
                if (!p.isNull()) {
                  try {
                    o.b1C_startReconnect = p.add(0x1c).readU8();
                    o.b2C_netConnectSuccess = p.add(0x2c).readU8();
                    o.i30_try = p.add(0x30).readU32();
                    o.f14_lastTime = p.add(0x14).readFloat();
                    o.f18_interval = p.add(0x18).readFloat();
                  } catch (e) { o.readErr = '' + e; }
                }
                g1Samples.push(o);
                L(o);
              }
            }
          });
          L({ k: 'arm', n: '闸1@0x16D6F2B' });
        } catch (e) { L({ k: 'arm-fail', n: 'g1', e: '' + e }); }

        // 真正发送点：mov ecx,0x2717
        try {
          Interceptor.attach(A(0x16D6FA4), {
            onEnter: function () {
              c.send++;
              if (c.send <= 8) L({ k: 'REAL-SEND', n: c.send, msid: 10007, tid: tid() });
            }
          });
          L({ k: 'arm', n: '发送点@0x16D6FA4' });
        } catch (e) { L({ k: 'arm-fail', n: 'send', e: '' + e }); }

        out.ok = true;
        out.note = 'armed126(只挂闸门)';
        out.log = globalThis.__L126;
        globalThis.__STAT126 = function () { return { g1: c.g1, send: c.send }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L126;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain126 = function () {
      var a = globalThis.__L126 || [];
      globalThis.__L126 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT126 ? globalThis.__STAT126() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
