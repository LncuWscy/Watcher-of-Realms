// 阶段245：WatchDog 的关闭判定条件（state=2 为什么还要关）
//
// 【probe244 铁证】
//   LoginTcpSocket: ip=127.0.0.1  port=4000
//                   timeout=5s    times=1
//                   state=2(Connected)  connectFailed=0
//   => 连接健康，但 WatchDog 仍在 5 秒后关它。
//
// 【LoginTcpSocketWatchDog.OnUpdate 的判定链（dis_pe 实证）】
//   0xFD56E3  Singleton<T>.get_Instance
//   0xFD56FD  mov rax,[rax+0x10]          内层对象
//   0xFD570A  mov rax,[rax+0xC0]          某字段（可能是登录状态对象）
//   0xFD5714  je 0xFD5792                 空 → 跳过
//   0xFD5716  cmp dword[rax+0x10], 0
//   0xFD571A  je 0xFD5792                 ==0 → 跳过
//   0xFD571C  test rdi,rdi / je
//   0xFD5728  mov rax,[rdx+0x1D0]         ★ 虚调用（Close）
//   0xFD5739  call rax
//
// 关键：0xFD5716 处 [rax+0x10] 必须 != 0 才会关。
//   [rax+0x10] 很可能就是 m_iLogin_NoConServerTimes 之类的计数。
//
// 本探针直读该值，并对比「关之前」与「不关」的差别。
(function () {
  function apply(exportsObj) {
    exportsObj.arm245 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L245 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L245.push(o); return o;
      };
      var snaps = [];

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0xFD5716), {
          onEnter: function () {
            var o = { k: 'COND', n: snaps.length + 1 };
            try { o.val10 = this.context.rax.add(0x10).readS32(); } catch (e) { o.val10 = -1; }
            try { o.obj = this.context.rax.toString(); } catch (e) {}
            try { o.lsockState = this.context.rdi.add(0x14).readS32(); } catch (e) {}
            try { o.lsockTimes = this.context.rdi.add(0x11c).readS32(); } catch (e) {}
            if (snaps.length < 6) snaps.push(o);
            L(o);
          }
        });
        L({ k: 'arm', n: 'COND@0xFD5716' });

        out.ok = true;
        out.note = 'armed245(WatchDog 条件值)';
        out.log = globalThis.__L245;
        globalThis.__STAT245 = function () { return { snaps: snaps.slice(0, 6) }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L245;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain245 = function () {
      var a = globalThis.__L245 || [];
      globalThis.__L245 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT245 ? globalThis.__STAT245() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
