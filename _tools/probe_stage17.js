// 阶段17：直接 hook 发包函数本体 0x2172CE0，抓每一次发包的 msgid 与调用者。
//
// 为什么换这个位置：
//   上一轮挂 0xFCE8A2（某个调用点）失败——运行时压根没执行到那里。
//   但发包函数本体 0x2172CE0(rcx=obj, edx=msgid, r8=buf) 是所有包的出口，
//   挂它必定命中，且能在 onEnter 读到 edx 与 returnAddress。
//
//   一旦确认 msgid=7 的真实调用者 RVA，就能精准 patch 那一处，
//   而不是继续在 0xFCE8xx 一带盲猜。
//
// 附带：如果确认所有包都过这个函数，那么直接在它内部过滤 edx==7
// 就是最干净的"不发公告包"方案——一处 patch 管住全部路径。
(function () {
  function apply(exportsObj) {
    exportsObj.arm17 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L17 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L17.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        var SEND = 0x2172CE0;
        var seen = {};

        Interceptor.attach(A(SEND), {
          onEnter: function (args) {
            try {
              var msgid = args[1].toInt32();       // edx
              var ra = this.returnAddress;
              var off = ra.sub(ga.base).toInt32();
              var key = msgid + '@' + off;
              seen[key] = (seen[key] || 0) + 1;

              // 每个 msgid 的前 3 次带调用栈，避免刷屏
              if (seen[key] > 3) return;

              var fr = [];
              try {
                fr = Thread.backtrace(this.context, Backtracer.ACCURATE)
                  .slice(1, 9)
                  .map(function (a) {
                    var m = Process.findModuleByAddress(a);
                    if (!m) return '?';
                    return (/GameAssembly/i.test(m.name) ? 'GA+' : m.name + '+')
                      + '0x' + a.sub(m.base).toString(16);
                  });
              } catch (e) { fr = ['bt-err']; }

              L({ k: 'send', msgid: msgid, ra: 'GA+0x' + off.toString(16),
                  n: seen[key], frames: fr });
            } catch (e) { L({ k: 'err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'send-fn', rva: '0x2172CE0' });

        // 同时确认 LoginGetBulletinCS 是否被走到
        try {
          Interceptor.attach(A(0xD3CE70), {
            onEnter: function () { L({ k: 'LoginGetBulletinCS' }); }
          });
        } catch (e) {}

        out.ok = true;
        out.note = 'armed17';
        out.log = globalThis.__L17;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L17;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain17 = function () {
      var a = globalThis.__L17 || [];
      globalThis.__L17 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
