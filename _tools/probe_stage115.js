// 阶段115：委托体卡点终局三分 —— 是否抛异常 / 是否进循环 / 是否返回
//
// 已确立的硬事实（全部经多次重复验证）：
//   probe110 (0xFD20A0/0xFD2257/0xFD2612/0xFD3282)：entry=3, upAl1=3, deleg=3, ret=0, exc=0
//   probe113 (0xFD20A0/0x1594DC0/0xFD3282)：hm=3, body=3, bodyRet=0, exit=0
//   probe114 (0x1594DC0/0x1595390/0xBC55E0/0x15957F0)：body=2, iter=0, clr=0, ret=0
//   probe112 (含 0xFD2646)：hm=0 + 8.3~9.5s 退出 -> 该 call 点不可 hook（探针自伤）
//   => 委托体被进入、但循环头 0x1595390 从未执行、也从不返回。
//      卡点在 0x1594DC0 ~ 0x1595390 这一段（约 1432 字节）内。
//
// 该段静态结构（dis_pe --scan 0x1594DC0 0x1595827）：
//   0x1594E9B  call 0x1408AE0  SdpString..ctor        （字符串构造）
//   0x1594F08  call 0x2E1560   （未在 script.json，本地函数 515B）
//   0x1594F32  call 0x2ED9CB0  Singleton<AnnouncementManager>.get_Instance
//   0x1594F48  je 0x15957F1    ★ 实例为 null -> 直接走异常抛桩
//   0x1594F63  call 0x11858C0  CDNHelper.SetCDNResParse
//   0x15952B5  call 0x2E1770   （比较器，尾部 jmp rax 走虚方法）
//   0x15952BC  jle 0x15956C8   ★ <=0 则整段循环被跳过
//   0x1595390  ★ 循环头（probe114 证明从未执行）
//   0x15957F1  call 0x62F7D0   IL2CPP 异常抛桩
//
// 本探针 3 点，跨函数分布、互相不干扰：
//   BODY  0x1594DC0  委托体入口                         （110/113/114 均验证可挂）
//   EXC   0x62F7D0   异常抛桩（连同调用方返回地址定位抛点）  （probe108 验证可挂）
//   ITER  0x1595390  循环头                             （probe114 验证可挂）
//
// 判定：
//   EXC 命中 -> 委托体在 0x1594Cxx~0x159538F 之间抛异常（null 解引用等），
//               并且这次异常很可能被上层 catch 吞掉，于是「既不返回也不报错」
//   EXC=0 且 ITER=0 且 BODY>0 -> 卡在某个阻塞调用里（非异常）
(function () {
  function apply(exportsObj) {
    exportsObj.arm115 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L115 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L115.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { body: 0, exc: 0, iter: 0 };

      function walk(ctx, n) {
        var r = [];
        try {
          var f = Thread.backtrace(ctx, Backtracer.FUZZY).slice(0, n || 16);
          for (var i = 0; i < f.length; i++) {
            try {
              var m = Process.findModuleByAddress(f[i]);
              r.push(m ? (m.name + '+0x' + f[i].sub(m.base).toInt32().toString(16)) : ('' + f[i]));
            } catch (e) { r.push('?'); }
          }
        } catch (e) { r.push('bt-err'); }
        return r;
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. 委托体入口
        try {
          Interceptor.attach(A(0x1594DC0), {
            onEnter: function () {
              c.body++;
              if (c.body <= 6) L({ k: 'BODY', n: c.body, tid: tid(), rcx: this.context.rcx.toString() });
            }
          });
          L({ k: 'arm', n: 'BODY@0x1594DC0' });
        } catch (e) { L({ k: 'arm-fail', n: 'body', e: '' + e }); }

        // 2. 异常抛桩：带完整栈，栈里第一帧 GameAssembly 地址就是抛点
        try {
          Interceptor.attach(A(0x62F7D0), {
            onEnter: function () {
              c.exc++;
              if (c.exc <= 10) L({ k: 'EXC', n: c.exc, tid: tid(), bt: walk(this.context, 18) });
            }
          });
          L({ k: 'arm', n: 'EXC@0x62F7D0' });
        } catch (e) { L({ k: 'arm-fail', n: 'exc', e: '' + e }); }

        // 3. 循环头
        try {
          Interceptor.attach(A(0x1595390), {
            onEnter: function () {
              c.iter++;
              if (c.iter <= 6) L({ k: 'ITER', n: c.iter, ebx: this.context.rbx.toInt32(), tid: tid() });
            }
          });
          L({ k: 'arm', n: 'ITER@0x1595390' });
        } catch (e) { L({ k: 'arm-fail', n: 'iter', e: '' + e }); }

        out.ok = true;
        out.note = 'armed115(终局三分)';
        out.log = globalThis.__L115;
        globalThis.__STAT115 = function () { return c; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L115;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain115 = function () {
      var a = globalThis.__L115 || [];
      globalThis.__L115 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT115 ? globalThis.__STAT115() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
