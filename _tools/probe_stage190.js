// 阶段190：钉住 OnGameSocketConnect 的越界点
//
// 【Player.log 铁证】
//   ArgumentOutOfRangeException: Index was out of range. Must be non-negative
//   and less than the size of the collection.  Parameter name: index
//     at NetworkUtils.OnGameSocketConnect (System.Boolean bSuccess)
//     at DelegateExportHelper+Delegate_Bool.Invoke (System.Boolean flag)
//     at NetTcpSocket.Update ()
//     at NetworkManager.Update ()
//     at GameInit.Update ()
//
//   => 这才是「发生错误」弹窗的真因，与 gsdk 的 err=-1 无关（那是干扰项）。
//
// 【静态定位】
//   OnGameSocketConnect(0x16D3560)
//     0x16D3582  movzx ebx, cl          bSuccess
//     0x16D363F  test bl, bl
//     0x16D3641  je 0x16D40C3           失败分支
//     成功分支里：
//       0x2ED9CB0 Singleton<object>.get_Instance   （多处）
//       0x16D11A0 NetworkReport.OnServerConnected
//       0x16D409D call 0x2176220  SendGameData<Cmd_Net_Connect_CS>  ★ 发握手
//   List 索引越界通常出现在 get_Item 之前的 length 检查缺失。
//
// 【本探针】
//   在 0x16D3641（分支点）与 0x16D409D（发握手）各挂一点，
//   读 rdi(=NetworkUtilContext) 的关键字段，判断哪个集合为空。
//   同时挂 0x16D11A0 看它是否被调用（有则说明走到了 Report）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm190 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L190 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L190.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var i32 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readS32(); } catch (e) {}
        return -999999;
      };
      var pv = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readPointer(); } catch (e) {}
        return null;
      };
      var isnull = function (q) { return !q || q.isNull(); };

      var ga = null;
      var c = { br: 0, brOk: 0, brFail: 0, snd: 0, rep: 0 };
      var ctxDump = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① 分支点：0x16D3641  test bl,bl 之后
        try {
          Interceptor.attach(A(0x16D3641), {
            onEnter: function () {
              c.br++;
              var bl = -1;
              try { bl = this.context.rbx.and(0xff).toInt32(); } catch (e) {}
              if (bl) c.brOk++; else c.brFail++;
              if (c.br <= 8) {
                var ctx = this.context.rdi;
                // NetworkUtilContext 常见字段：0x20/0x28/0x30 若干集合
                var parts = [];
                for (var off = 0x10; off <= 0x60; off += 8) {
                  var q = pv(ctx, off);
                  parts.push('+' + off.toString(16) + '=' +
                             (isnull(q) ? 'N' : (i32(q, 0x18) >= 0 ? 'L' + i32(q, 0x18) : 'P')));
                }
                ctxDump.push(parts.join(' '));
                L({ k: 'BRANCH', n: c.br, bSuccess: bl,
                  ctx: isnull(ctx) ? 'NULL' : ctx.toString(),
                  fields: parts.join(' '), tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'BRANCH@0x16D3641' });
        } catch (e) { L({ k: 'arm-fail', n: 'br', e: '' + e }); }

        // ② 发握手
        try {
          Interceptor.attach(A(0x16D409D), {
            onEnter: function () {
              c.snd++;
              if (c.snd <= 6) L({ k: 'SEND-NET-CONNECT', n: c.snd, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'SEND@0x16D409D (SendGameData<Net_Connect_CS>)' });
        } catch (e) { L({ k: 'arm-fail', n: 'snd', e: '' + e }); }

        // ③ NetworkReport.OnServerConnected
        try {
          Interceptor.attach(A(0x16D11A0), {
            onEnter: function () {
              c.rep++;
              if (c.rep <= 4) L({ k: 'REPORT-CONNECTED', n: c.rep, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'REP@0x16D11A0' });
        } catch (e) { L({ k: 'arm-fail', n: 'rep', e: '' + e }); }

        out.ok = true;
        out.note = 'armed190(OnGameSocketConnect 越界定位)';
        out.log = globalThis.__L190;
        globalThis.__STAT190 = function () {
          return { br: c.br, brOk: c.brOk, brFail: c.brFail, snd: c.snd,
                   rep: c.rep, fields: ctxDump.slice(0, 6) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L190;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain190 = function () {
      var a = globalThis.__L190 || [];
      globalThis.__L190 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT190 ? globalThis.__STAT190() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
