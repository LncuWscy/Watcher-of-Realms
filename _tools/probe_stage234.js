// 阶段234：三条应答都到了，那到底卡在哪
//
// 【probe232 修正后的铁证】
//   OnGameServerMsgReceive 收到的 msgid 序列（15 次）：
//     10002/0, (失效), 10102/0, 10008/0, (失效), 10002/0, ...
//   每条应答客户端**都收到了**，rspcode 都是 0（正常）。
//
//   之前「10008 handler 零命中」的判断是错的 —— 那个 hook 位置
//   （0x11D9A50 / 0x2E54740）只是没被这条路径调用，
//   不代表消息没到。
//
// 【现在真实卡点】
//   三条 SC 全部送达且 rspcode=0，但客户端仍然：
//     · 不发业务包（BigMap_GetInit / SRPG_GetInit）
//     · 6 秒后重连
//
//   说明「握手完成 → 业务首包」之间有一道门。
//
// 本探针：抓 10008 被处理**之后**客户端做了什么，
//   重点看有没有 Lua 层的调用（业务逻辑多在 Lua）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm234 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L234 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L234.push(o); return o;
      };
      var c = { onrecv: 0 };

      function bt(ctx) {
        try {
          return Thread.backtrace(ctx, Backtracer.ACCURATE).map(function (a) {
            var m = null;
            try { m = Process.findModuleByAddress(a); } catch (e) {}
            return m ? (m.name + '+0x' + a.sub(m.base).toString(16)) : a.toString();
          }).slice(0, 10);
        } catch (e) { return ['ERR']; }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0x16D4180), {
          onEnter: function () {
            c.onrecv++;
            var mid = -1;
            try {
              var p = this.context.rcx;
              if (p && !p.isNull()) mid = p.readS32();
            } catch (e) {}
            if (mid === 10008 && c.onrecv < 40) {
              L({ k: 'GOT-10008', n: c.onrecv, st: bt(this.context).join(' <- ') });
            }
          }
        });
        L({ k: 'arm', n: 'ONRECV@0x16D4180 (只要 10008 的栈)' });

        out.ok = true;
        out.note = 'armed234(10008 处理栈)';
        out.log = globalThis.__L234;
        globalThis.__STAT234 = function () { return { onrecv: c.onrecv }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L234;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain234 = function () {
      var a = globalThis.__L234 || [];
      globalThis.__L234 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT234 ? globalThis.__STAT234() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
