// 阶段242：WatchDog 关的是哪条连接 + 关闭条件
//
// 【probe241 栈】
//   GameAssembly+0xfd573b  ← LoginTcpSocketWatchDog.OnUpdate 内
//   GameAssembly+0x2eda504
//   GameAssembly+0x16cd7b2  NetworkManager.Update
//   GameAssembly+0xec70b9   GameInit.Update
//
// 【静态】
//   0xFD56E3  Singleton<T>.get_Instance
//   0xFD56FD  mov rax,[rax+0x10]     取内层对象
//   0xFD570A  mov rax,[rax+0xC0]     取某字段
//   0xFD5714  je 0xFD5792           空则跳过
//   0xFD5716  cmp dword[rax+0x10],0
//   0xFD571A  je 0xFD5792
//   0xFD5728  mov rax,[rdx+0x1D0]    ★ 虚调用（Close/Disconnect）
//   0xFD5739  call rax
//
// 本探针：
//   ① 在 0xFD5728 前读 rdi（就是被关的对象），打印其 class name，
//      判断是 NetTcpSocket（游戏服）还是 LoginTcpSocket
//   ② 读调用前的关键计数/时间字段，看是不是超时
(function () {
  function apply(exportsObj) {
    exportsObj.arm242 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L242 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L242.push(o); return o;
      };
      var c = { n: 0 };
      var classes = [];

      function klassName(p) {
        try {
          if (!p || p.isNull()) return 'NULL';
          var k = p.readPointer();
          if (k.isNull()) return 'no-klass';
          var np = k.add(0x10).readPointer();
          if (np.isNull()) return 'no-name';
          return np.readUtf8String();
        } catch (e) { return 'ERR'; }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0xFD5728), {
          onEnter: function () {
            c.n++;
            var obj = this.context.rdi;
            var nm = klassName(obj);
            var info = { k: 'WATCHDOG-CLOSE', n: c.n, cls: nm };
            // 读几个可能的计时字段
            try { info.f40 = obj.add(0x40).readS64().toString(); } catch (e) {}
            try { info.f14 = obj.add(0x14).readS32(); } catch (e) {}
            try { info.f48 = obj.add(0x48).readU8(); } catch (e) {}
            try { info.f49 = obj.add(0x49).readU8(); } catch (e) {}
            if (classes.length < 6) classes.push(nm);
            L(info);
          }
        });
        L({ k: 'arm', n: 'CLOSE-SITE@0xFD5728' });

        out.ok = true;
        out.note = 'armed242(WatchDog 关闭对象归因)';
        out.log = globalThis.__L242;
        globalThis.__STAT242 = function () { return { n: c.n, classes: classes.slice(0, 6) }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L242;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain242 = function () {
      var a = globalThis.__L242 || [];
      globalThis.__L242 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT242 ? globalThis.__STAT242() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
