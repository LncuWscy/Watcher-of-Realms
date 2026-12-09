// 阶段216：10008 的接收路径为什么断了 —— 换成从 Net 层入口直接注入验证
//
// 【已排除】
//   probe211: Exchange_SessionKey_SC 的 Unpack(0x2E54740) / handler(0x11D9A50) 零命中
//   probe214: 客户端 receiveCallback_imp 的 lens 从第 4 个起全是 0（EOF）
//   probe215: 那些 CloseSocket 来自 LoginTcpSocketWatchDog（登录服看门狗），与游戏服无关
//   服务端: 10008 每次都发了（25B 明文 → 29B 帧）
//
// 【本探针】
// 不再依赖网络：直接在客户端进程内调用
//   NetUtil.PackUtil.Unpack<Cmd_Net_Exchange_SessionKey_SC> 的 Unpack
// 传入服务端构造的同一份字节，看会不会成功。
// 若成功 → 问题在封装/路由；若失败 → 问题在结构体本身。
//
// 更稳的替代（本探针实际做）：
//   把 10008 的 **帧字节** 直接喂给 NetTcpSocket.receiveCallback_imp
//   无法轻易构造 IAsyncResult，因此改为：
//   ① 记录 10008 到达时 receiveCallback_imp 的 nRetLen
//   ② 记录 OnGameServerMsgReceive 的 msgid 序列，看 10008 是否出现在里面
(function () {
  function apply(exportsObj) {
    exportsObj.arm216 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L216 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L216.push(o); return o;
      };
      var ids = [];
      var lens = [];
      var c = { rcv: 0, deliv: 0 };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 收到的字节数（区分登录服 / 游戏服：用 this 指针）
        try {
          Interceptor.attach(A(0x21FEE10), {
            onEnter: function () {
              c.rcv++;
              var n = -1, sock = '?';
              try { n = this.context.r8.toInt32(); } catch (e) {}
              try { sock = this.context.rcx.toString(); } catch (e) {}
              if (lens.length < 60) lens.push(n + '@' + sock);
            }
          });
          L({ k: 'arm', n: 'RCV@0x21FEE10' });
        } catch (e) { L({ k: 'arm-fail', n: 'rcv', e: '' + e }); }

        // 交付 msgid
        try {
          Interceptor.attach(A(0x16D4180), {
            onEnter: function () {
              c.deliv++;
              var mid = -1;
              try {
                var p = this.context.rcx;
                if (p && !p.isNull()) mid = p.add(0x1c).readS32();
              } catch (e) {}
              if (ids.length < 60) ids.push(mid);
            }
          });
          L({ k: 'arm', n: 'DELIV@0x16D4180' });
        } catch (e) { L({ k: 'arm-fail', n: 'deliv', e: '' + e }); }

        out.ok = true;
        out.note = 'armed216(10008 路由对账)';
        out.log = globalThis.__L216;
        globalThis.__STAT216 = function () {
          return { rcvN: c.rcv, delivN: c.deliv,
                   lens: lens.slice(0, 60), ids: ids.slice(0, 60) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L216;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain216 = function () {
      var a = globalThis.__L216 || [];
      globalThis.__L216 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT216 ? globalThis.__STAT216() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
