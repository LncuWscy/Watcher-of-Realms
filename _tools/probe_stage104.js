// 阶段104：HandleMessage 全链一次性观测（委托调用 → CheckForceUpdate → InitGameServer）
//
// 配合 WOR_CU_FULL=1（补全所有字段，含 sExt）消除字段缺失干扰。
// 一次运行打全部关键点：
//   ENTER   0xFD20A0  HandleMessage 入口
//   UNPACK  0xFD2255  Unpack 后（al）
//   J       0xFD2609  test r14,r14
//   DELEG   0xFD2646  委托调用（m_ParseLoginCheckUpgradeExtFunc）
//   DELEGR  0xFD264B  委托返回
//   CFU     0xFD282D  CheckForceUpdate 调用
//   CFUR    0xFD2832  CheckForceUpdate 后（al）
//   INIT    0xFD2A60  InitGameServer 调用
(function () {
  function apply(exportsObj) {
    exportsObj.arm104 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L104 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L104.push(o); return o; };

      var ga = null;
      var cnt = {};

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        function mk(rva, name, fn) {
          try {
            Interceptor.attach(A(rva), {
              onEnter: function () {
                cnt[name] = (cnt[name] || 0) + 1;
                var rec = { k: name, n: cnt[name] };
                if (fn) { try { fn.call(this, rec); } catch (e) { rec.e = '' + e; } }
                if (cnt[name] <= 5) L(rec);
              }
            });
          } catch (e) { L({ k: 'arm-fail', n: name, e: '' + e }); }
        }

        mk(0xFD20A0, 'ENTER', function (r) {
          var rdx = this.context.rdx;
          if (!rdx.isNull()) { try { r.msgid = rdx.readS32(); } catch (e) {} }
        });
        mk(0xFD2255, 'UNPACK', function (r) { r.al = this.context.rax.toInt32() & 0xff; });
        mk(0xFD2609, 'J', function (r) { r.r14 = this.context.r14.isNull() ? 'NULL' : this.context.r14.toString(); });
        mk(0xFD2646, 'DELEG', function (r) {
          r.rcx = this.context.rcx.isNull() ? 'NULL' : this.context.rcx.toString();
        });
        mk(0xFD264B, 'DELEGR', function (r) { r.rax = this.context.rax.isNull() ? 'NULL' : this.context.rax.toString(); });
        mk(0xFD282D, 'CFU', function (r) {});
        mk(0xFD2832, 'CFUR', function (r) { r.al = this.context.rax.toInt32() & 0xff; });
        mk(0xFD2A60, 'INIT', function (r) {});

        L({ k: 'arm', n: '全链8点' });

        out.ok = true;
        out.note = 'armed104';
        out.log = globalThis.__L104;
        globalThis.__STAT104 = function () { return cnt; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L104;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain104 = function () {
      var a = globalThis.__L104 || [];
      globalThis.__L104 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT104 ? globalThis.__STAT104() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
