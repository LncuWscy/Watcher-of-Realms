// 阶段116：委托体阻塞点二分 —— 精确定位「进入体后、循环前」卡在哪个子调用
//
// 已确立（多次重复，全部可信）：
//   probe113  hm=3, body=3, bodyRet=0, exit=0    委托体进入但从不返回
//   probe114  body=2, iter=0, clr=0, ret=0       循环头从未执行
//   probe115  body=2~3, exc=0, iter=0            没有抛异常
//   probe112  含 0xFD2646 立即退化              0xFD2646 不可 hook
//   => 委托体在 0x1594DC0 ~ 0x159538F 之间阻塞于某个同步调用（非异常、非死循环）。
//
// 该段内按顺序有 5 个实质调用：
//   0x1594E9B  → 0x1408AE0  SdpString..ctor                （字符串构造）
//   0x1594F08  → 0x2E1560  （本地函数 515B，script.json 无记录）
//   0x1594F32  → 0x2ED9CB0  Singleton<AnnouncementManager>.get_Instance
//   0x1594F63  → 0x11858C0  CDNHelper.SetCDNResParse
//   0x15952B5  → 0x2E1770  （比较器，尾部 jmp rax 走虚方法）
// 其后 0x15952BC jle 0x15956C8 会跳过整段循环。
//
// 探针策略：探针 A 挂前两个调用，探针 B 挂后两个调用。
// 一次只挂 4 点以内，实测哪两个「进入有、返回无」，即为阻塞点。
// 环境变量 WOR_P116_HALF 选 A / B。
(function () {
  function apply(exportsObj) {
    // 目标对：进入/返回都记，onLeave 不触发即为阻塞点
    var HALVES = {
      // A：SdpString..ctor + 0x2E1560
      A: [[0x1408AE0, 'SdpString..ctor@0x1408AE0'], [0x2E1560, 'fn0x2E1560']],
      // B：AnnouncementManager.get_Instance + SetCDNResParse
      B: [[0x2ED9CB0, 'AnnouncementMgr.get_Instance@0x2ED9CB0'], [0x11858C0, 'CDNHelper.SetCDNResParse@0x11858C0']],
      // C：比较器 0x2E1770
      C: [[0x2E1770, 'cmpftn0x2E1770']]
    };

    exportsObj.arm116 = function (half) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L116 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L116.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { body: 0, targets: {} };
      var pair = HALVES[String(half).toUpperCase()] || HALVES.A;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 委托体入口作对照（110/113/114/115 均验证可挂）
        try {
          Interceptor.attach(A(0x1594DC0), {
            onEnter: function () {
              c.body++;
              if (c.body <= 6) L({ k: 'BODY', n: c.body, tid: tid() });
            }
          });
        } catch (e) { L({ k: 'arm-fail', n: 'body', e: '' + e }); }

        for (var i = 0; i < pair.length; i++) {
          (function (rva, label) {
            var st = { in: 0, out: 0 };
            c.targets[label] = st;
            try {
              Interceptor.attach(A(rva), {
                onEnter: function () {
                  st.in++;
                  if (st.in <= 6) L({ k: 'IN', label: label, n: st.in, tid: tid() });
                },
                onLeave: function () {
                  st.out++;
                  if (st.out <= 6) L({ k: 'OUT', label: label, n: st.out, tid: tid(),
                    rax: this.context.rax.toString() });
                }
              });
              L({ k: 'arm', n: label });
            } catch (e) { L({ k: 'arm-fail', n: label, e: '' + e }); }
          })(pair[i][0], pair[i][1]);
        }

        out.ok = true;
        out.note = 'armed116 half=' + String(half).toUpperCase();
        out.log = globalThis.__L116;
        globalThis.__STAT116 = function () {
          var s = { body: c.body };
          for (var k in c.targets) s[k] = c.targets[k].in + '/' + c.targets[k].out;
          return s;
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L116;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain116 = function () {
      var a = globalThis.__L116 || [];
      globalThis.__L116 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT116 ? globalThis.__STAT116() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
