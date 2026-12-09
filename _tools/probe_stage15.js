// 阶段15：两条路一起验证。
//
// A. 定位 msgid=7 的真实发送链
//    Cmd_Login_GetBulletin_CS.Pack 在 RVA 0x2E50AC0。上一轮扫 call rel32 为 0 处，
//    说明它是经函数指针(call rax)调用的 —— 但 **Interceptor.attach 依然能命中**，
//    因为挂的是函数本体而不是调用点。这里在 onEnter 抓调用栈，拿到真正的调用者 RVA。
//
// B. 主动触发 CheckUpgrade（绕开公告 + 抢在 10 秒超时之前）
//    LoginUtility.LoginCheckUpgradeCS(Action<bool>) 在 RVA 0xD3D090。
//    反汇编 0xD3D090：
//      0xD3D114 call 0xD460E0        ; 取 LoginContext
//      0xD3D12C call 0xF06040        ; GetOrCreate<LoginUtilityContext>
//      0xD3D167 movss [rbx+0x14],xmm0 ; m_LoginTime = now
//      0xD3D16C mov word [rbx+0x18],0 ; m_bLoginAuth=0 m_bLoginGetZone=0
//      0xD3D172 mov byte [rbx+0x1a],1 ; m_bLoginCheckUpgrade=1
//      0xD3D188 mov [r8],rdi          ; 存回调（null 时不装）
//    传 NULL 回调即走同步路径：自己把 CheckUpgrade_CS 发出去。
//    这样客户端根本不需要等公告响应，10 秒超时窗口也就用不上。
(function () {
  function apply(exportsObj) {
    exportsObj.arm15 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L15 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L15.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ---------- A. 公告请求的发送链 ----------
        try {
          Interceptor.attach(A(0x2E50AC0), {
            onEnter: function () {
              var fr = [];
              try {
                fr = Thread.backtrace(this.context, Backtracer.ACCURATE)
                  .slice(0, 14)
                  .map(function (a) {
                    var m = Process.findModuleByAddress(a);
                    if (!m) return '?';
                    if (/GameAssembly/i.test(m.name)) {
                      return 'GA+0x' + a.sub(m.base).toString(16);
                    }
                    return m.name + '+0x' + a.sub(m.base).toString(16);
                  });
              } catch (e) { fr = ['bt-err']; }
              L({ k: 'bulletin-pack', frames: fr });
            }
          });
          L({ k: 'arm', n: 'GetBulletin_CS.Pack', rva: '0x2E50AC0' });
        } catch (e) { L({ k: 'err', w: 'pack', e: '' + e }); }

        var cuAddr = A(0xD3D090);
        // ---------- B. 触发 CheckUpgrade ----------
        // 上一版用 0x5810330 解类指针失败（该地址语义判断错误，读出来不是 iL2cpp 类对象）。
        // 换一条不依赖静态区解引用的路：
        //   hook 0xD3D090 的 onEnter，此时 rcx 就是客户端自己传进来的 Action<bool>。
        //   如果在 onEnter 里发现 rcx 为空（客户端打算走同步分支），我们什么都不做；
        //   如果非空，同样什么都不做 —— 关键是**记录它**，从而知道客户端何时自己发起。
        //   真正要做的推进，交给 Python 侧在 Auth_SC 之后再调一次 fireCU2()。
        //
        // fireCU2：不传参调用 0xD3D090 的「同步分支入口」0xD3D114 之后的部分不可行，
        // 因为会跳过 m_LoginTime 更新。改为：直接调用 0xD3D090，参数用
        // **上一次客户端自己传进来的回调**（从 hook 里缓存）。
        var lastCb = ptr(0);
        var haveCb = false;
        try {
          Interceptor.attach(A(0xD3D090), {
            onEnter: function () {
              var cb = ctx.rcx;
              if (!cb.isNull()) { lastCb = cb; haveCb = true; }
              L({ k: 'cu-enter', cb: cb.toString(), have: haveCb });
            }
          });
          L({ k: 'arm', n: 'LoginCheckUpgradeCS', rva: '0xD3D090' });
        } catch (e) { L({ k: 'err', w: 'cu', e: '' + e }); }

        globalThis.__fireCU = function () {
          try {
            if (!haveCb) {
              L({ k: 'fireCU', ok: 0, why: '尚无可用回调（客户端未调用过 LoginCheckUpgradeCS）' });
              return JSON.stringify({ ok: false, why: 'no-cb' });
            }
            var f = new NativeFunction(cuAddr, 'void', ['pointer']);
            f(lastCb);
            L({ k: 'fireCU', ok: 1, cb: lastCb.toString() });
            return JSON.stringify({ ok: true, cb: lastCb.toString() });
          } catch (e) {
            L({ k: 'fireCU', ok: 0, e: '' + e });
            return JSON.stringify({ ok: false, e: '' + e });
          }
        };

        out.ok = true;
        out.note = 'armed15';
        out.log = globalThis.__L15;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L15;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain15 = function () {
      var a = globalThis.__L15 || [];
      globalThis.__L15 = [];
      return JSON.stringify({ log: a });
    };

    exportsObj.fireCU = function () {
      if (!globalThis.__fireCU) return JSON.stringify({ ok: false, e: 'not armed' });
      return globalThis.__fireCU();
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
