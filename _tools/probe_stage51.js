// 阶段51：追 msgid=7 发送时的返回地址，定位真正的发送调用点
//
// 阶段50 结果：
//   SendData 记录到 msgid=7，但 BULLETIN-SKIP(0xFCE340) 没触发。
//   → msgid=7 不走 SendCmd_Login_GetBulletin_CS，从别处直接调 SendData。
//
// 本探针：在 SendData 命中 msgid=7 时，读返回地址（调用者），
//         用 Backtracer 拿调用栈，定位真正的发送点。
(function () {
  function apply(exportsObj) {
    exportsObj.arm51 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L51 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L51.push(o); return o; };

      var ga = Process.getModuleByName('GameAssembly.dll');
      var A = function (r) { return ga.base.add(r); };
      var tag = function (p) {
        try {
          var m = Process.findModuleByAddress(p);
          if (m === null) return p.toString();
          if (m.name === 'GameAssembly.dll') return 'GA+0x' + p.sub(m.base).toInt32().toString(16);
          return m.name + '+0x' + p.sub(m.base).toInt32().toString(16);
        } catch (e) { return '?'; }
      };

      try {
        Interceptor.attach(A(0x2172CE0), {
          onEnter: function (args) {
            try {
              var msgid = args[1].toInt32();
              if (msgid !== 7) return;
              var ret = this.returnAddress;
              var rec = {
                k: 'SEND7',
                ret: tag(ret),
                retRaw: ret.toString()
              };
              // 调用栈（去掉前 2 层自身）
              try {
                rec.bt = Thread.backtrace(this.context, Backtracer.ACCURATE)
                  .slice(1, 8).map(tag);
              } catch (e) { rec.btErr = '' + e; }
              L(rec);
            } catch (e) { L({ k: 'err', e: '' + e }); }
          }
        });
        L({ k: 'hooked', n: 'SendData(msgid=7 追踪)', rva: '0x2172CE0' });

        out.ok = true;
        out.note = 'armed51';
        out.log = globalThis.__L51;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L51;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain51 = function () {
      var a = globalThis.__L51 || [];
      globalThis.__L51 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
