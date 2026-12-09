// 阶段125：读 NetworkUtilContext 状态 —— 为什么 Exchange_SessionKey 不真正发出
//
// 已确立（probe124 + 静态反汇编）：
//   SendExchangeSessionKey(0x16D6E80) 被调用 1559 次
//   但它内部 0x16D6FA9 call 0x1CC68D0 = SendGameData<Cmd_Net_Exchange_SessionKey_CS>
//   服务端 4106 从头到尾收到 0 字节 => 真正的 send 没发生
//
// NetworkUtilContext 字段（dump.cs 权威，TypeDefIndex 8234）：
//   +0x10 float m_fHelloTime
//   +0x14 float m_fExchangeSessionKeyTime          ← 上次发送时间
//   +0x18 float m_fSendExchangeSessionKeyInterval  ← 发送间隔
//   +0x1C bool  m_bStartReconnect                  ← 重连中？
//   +0x20 float m_fReconectTime
//   +0x24 bool  m_bIsReconnect
//   +0x28 uint  m_iReconnectCount
//   +0x2C bool  m_bNetConnectSuccess               ← 网络连接成功标志（关键）
//   +0x30 int   m_iTryConnectCount
//
// SendExchangeSessionKey 内的三道闸（静态）：
//   0x16D6F07 test rax,rax / je 0x16D6FF6      单例为空 -> 抛异常
//   0x16D6F2B cmp byte [rax+0x1c],0 / jne 0x16D6FD9   ★ 重连中 -> 直接返回
//   0x16D6F64 comiss xmm0,[rbx+0x18] / jbe 0x16D6FD9  ★ 未到间隔 -> 直接返回
//
// 本探针 2 点：
//   ESK   0x16D6E80  入口（rbx 稍后才赋值，故在返回点读）
//   RET   0x16D6FD9  提前返回分支（命中说明被闸挡住）
// 外加在入口后读全局单例指针，把 +0x10~+0x30 整段打印出来。
(function () {
  function apply(exportsObj) {
    exportsObj.arm125 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L125 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L125.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { esk: 0, earlyRet: 0, dumped: 0, dumped2: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 入口：注 → 在 0x16D6F02 之后 rax 才是单例，故入口只计数
        try {
          Interceptor.attach(A(0x16D6E80), {
            onEnter: function () { c.esk++; }
          });
          L({ k: 'arm', n: 'ESK入口@0x16D6E80' });
        } catch (e) { L({ k: 'arm-fail', n: 'esk', e: '' + e }); }

        // 0x16D6F07 与 0x16D6F1F 都没命中，说明早退发生在其他路径。
        // 直接挂两道闸的判定指令本身：
        //   0x16D6F2B  cmp byte ptr [rax+0x1c], 0   -> rax = 单例，读 +0x1C
        //   0x16D6F64  comiss xmm0, [rbx+0x18]      -> 读间隔比较现场
        try {
          Interceptor.attach(A(0x16D6F2B), {
            onEnter: function () {
              if (c.dumped >= 4) return;
              c.dumped++;
              var p = this.context.rax;
              var o = { k: 'GATE-1C', n: c.dumped, rax: p.isNull() ? 'NULL' : p.toString() };
              if (!p.isNull()) {
                try {
                  o.b1C_startReconnect = p.add(0x1c).readU8();
                  o.b2C_netConnectSuccess = p.add(0x2c).readU8();
                  o.i30_try = p.add(0x30).readU32();
                } catch (e) { o.readErr = '' + e; }
              }
              L(o);
            }
          });
          L({ k: 'arm', n: '闸门1C@0x16D6F2B' });
        } catch (e) { L({ k: 'arm-fail', n: 'gate1c', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D6F5F), {
            onEnter: function () {
              if (c.dumped2 >= 4) return;
              c.dumped2++;
              var rbx = this.context.rbx;
              var o = { k: 'GATE-INTERVAL', n: c.dumped2, rbx: rbx.isNull() ? 'NULL' : rbx.toString() };
              try {
                o.f14_lastTime = rbx.add(0x14).readFloat();
                o.f18_interval = rbx.add(0x18).readFloat();
                o.xmm0_now = this.context.xmm0.toString();
              } catch (e) { o.readErr = '' + e; }
              L(o);
            }
          });
          L({ k: 'arm', n: '闸门间隔@0x16D6F5F' });
        } catch (e) { L({ k: 'arm-fail', n: 'gateint', e: '' + e }); }

        // 提前返回分支（三道闸任一命中都跳到这里）
        try {
          Interceptor.attach(A(0x16D6FD9), {
            onEnter: function () {
              c.earlyRet++;
              if (c.earlyRet <= 5) L({ k: 'EARLY-RET', n: c.earlyRet, tid: tid() });
            }
          });
          L({ k: 'arm', n: '提前返回@0x16D6FD9' });
        } catch (e) { L({ k: 'arm-fail', n: 'ret', e: '' + e }); }

        out.ok = true;
        out.note = 'armed125(NetworkUtilContext状态)';
        out.log = globalThis.__L125;
        globalThis.__STAT125 = function () {
          return { esk: c.esk, earlyRet: c.earlyRet };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L125;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain125 = function () {
      var a = globalThis.__L125 || [];
      globalThis.__L125 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT125 ? globalThis.__STAT125() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
