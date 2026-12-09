// 阶段250：LoginTcpSocketWatchDog.OnUpdate 失败分支的「真实对象身份」
//
// 【probe245 已实测】
//   0xFD5716 处 [rax+0x10] 恒为 0 → 必然走 je 0xFD5792（失败分支）
//   → ReportLoginFailed(err=0x56/0x65/0xCF) → ConnectLoginServer 重连
//   所以「客户端认为登录未完成」，尽管 socket state=2。
//
// 【静态链（dis_pe 实证，0xFD5610 起）】
//   0xFD569E  call 0xD460E0                     ; 取某静态容器
//   0xFD56B6  call 0xF06040                     ; GlobalData.GetOrCreate<T>(...) → rbx 上下文
//   0xFD56DC  mov rcx,[0x582D2F0]               ; TypeInfo 槽
//   0xFD56E3  call 0x2ED9CB0                    ; Singleton<T>.get_Instance
//   0xFD56E8  mov rcx,[0x582D2F0]               ; 同一槽（两次）
//   0xFD56EF  call 0x2ED9CB0
//   0xFD56FD  mov rax,[rax+0x10]
//   0xFD570A  mov rax,[rax+0xC0]
//   0xFD5716  cmp dword[rax+0x10],0   ★ 判据
//
// 本探针：
//   ① 在 0xFD56E3 入口读 rcx(TypeInfo) → klass=[rcx] → klass+0x10 = 类名
//   ② 在 0xFD5716 读整条链：单例→+0x10→+0xC0→+0x10/+0x14/... 全字段
//   ③ 同时读 rbx(上下文) 的 0x10/0x14/0x18/0x1a
//   ④ 记录 rsi(WatchDog).m_bSendConnectError(+0x10) 与 rdi(iCurrConnectTimes, +0x11c)
(function () {
  function apply(exportsObj) {
    exportsObj.arm250 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L250 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L250.push(o); return o; };

      function clsName(klassPtr) {
        try {
          if (!klassPtr || klassPtr.isNull()) return 'NULL';
          var nm = klassPtr.add(0x10).readPointer();
          if (!nm || nm.isNull()) return 'noname';
          return nm.readUtf8String(64) || '?';
        } catch (e) { return 'ERR'; }
      }

      var seen = { ti: 0, chain: 0, wd: 0 };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① 单例类型身份（低频：OnUpdate 每帧，但只取前 4 次）
        Interceptor.attach(A(0xFD56E3), {
          onEnter: function () {
            if (seen.ti >= 4) return;
            seen.ti++;
            var o = { k: 'TI', n: seen.ti };
            try {
              var ti = this.context.rcx;
              o.ti = ti.toString();
              var klass = ti.readPointer();
              o.klass = klass.toString();
              o.name = clsName(klass);
            } catch (e) { o.err = '' + e; }
            L(o);
          }
        });
        L({ k: 'arm', n: 'TI@0xFD56E3' });

        // ② 判据链
        Interceptor.attach(A(0xFD5716), {
          onEnter: function () {
            if (seen.chain >= 3) return;
            seen.chain++;
            var o = { k: 'CHAIN', n: seen.chain };
            try {
              var p = this.context.rax;
              o.obj = p.toString();
              o.v10 = p.add(0x10).readS32();
              o.v14 = p.add(0x14).readS32();
              o.v18 = p.add(0x18).readS32();
              o.v1c = p.add(0x1c).readS32();
              o.v20 = p.add(0x20).readS32();
              o.klass = clsName(p.readPointer());
            } catch (e) { o.err = '' + e; }
            // 上下文 rbx 在 0xFD5716 时不在寄存器里（rbx 后段才装），故只在 rsi/rdi 上取
            try {
              var wd = this.context.rsi;
              o.wdSendErr = wd.add(0x10).readU8();
            } catch (e) {}
            try {
              var ls = this.context.rdi;
              o.lsState = ls.add(0x14).readS32();
              o.lsTimes = ls.add(0x11c).readS32();
              o.lsPort = ls.add(0x108).readS32();
            } catch (e) {}
            L(o);
          }
        });
        L({ k: 'arm', n: 'CHAIN@0xFD5716' });

        // ③ ReportLoginFailed 的 errType（看落到 0x56/0x65/0xCF 哪一支）
        Interceptor.attach(A(0xFD580C), {
          onEnter: function () {
            if (seen.wd >= 3) return;
            seen.wd++;
            var o = { k: 'FAIL', n: seen.wd };
            try { o.errType = this.context.rdx.toInt32(); } catch (e) {}
            try { o.times = this.context.rdi.add(0x11c).readS32(); } catch (e) {}
            L(o);
          }
        });
        L({ k: 'arm', n: 'FAIL@0xFD580C' });

        // ④ 真正重连入口
        Interceptor.attach(A(0xFD4530), {
          onEnter: function () {
            L({ k: 'RECONNECT', n: 'ConnectLoginServer' });
          }
        });
        L({ k: 'arm', n: 'Reconnect@0xFD4530' });

        out.ok = true;
        out.note = 'armed250(失败分支身份)';
        out.log = globalThis.__L250;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L250;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain250 = function () {
      var a = globalThis.__L250 || [];
      globalThis.__L250 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
