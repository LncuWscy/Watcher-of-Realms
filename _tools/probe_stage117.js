// 阶段117：0x2E1560 内部阻塞点定位 —— 该函数无循环，逐调用二分必中
//
// 已确立（全部多次重复验证）：
//   probe116  SdpString..ctor in/out = 2/2（正常），fn0x2E1560 in/out = 2/0（阻塞）
//   => 委托体 <PackLoginCheckUpgradeExt>b__33_0 卡死在 0x2E1560 内部。
//
// 0x2E1560 静态结构（dis_pe --scan 0x2E1560 0x2E1763，函数 [0x2E1560,0x2E1763) 515B）：
//   0x2E163A  call 0x140A0D0  SdpString.AssetValid
//   0x2E1676  call 0x2D9D70  （script.json 无记录，本地函数）
//   0x2E16BE  call 0x343CF60  ThreadLocal<SdpPacker>.get_Value
//   0x2E175A  jmp rax        ★ 尾调用（虚方法 / 委托）
//   0x2E175D  call 0x62F7D0  IL2CPP 异常抛桩
//   整函数没有向后跳转 -> 没有循环，只能是同步阻塞。
//
// 本探针只挂 3 点（含一个已知安全入口作对照），全部跨函数分布：
//   FN    0x2E1560  被卡函数入口      （probe116 验证可挂）
//   AV    0x140A0D0  AssetValid        （第一嫌疑）
//   TL    0x343CF60  ThreadLocal.Value （第二嫌疑；ThreadLocal 首次访问会惰性构造）
//
// 判定：in>out 的那个就是阻塞点；FN in>0 但三个子调用都 in==out
//       -> 阻塞在 0x2E175A 的 jmp rax 尾调用目标里。
(function () {
  function apply(exportsObj) {
    exportsObj.arm117 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L117 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L117.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { fn: 0, av: 0, tl: 0, avOut: 0, tlOut: 0, fnOut: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x2E1560), {
            onEnter: function () {
              c.fn++;
              if (c.fn <= 6) L({ k: 'FN-IN', n: c.fn, tid: tid(),
                rcx: this.context.rcx.toString(), rdx: this.context.rdx.toString() });
            },
            onLeave: function () {
              c.fnOut++;
              if (c.fnOut <= 6) L({ k: 'FN-OUT', n: c.fnOut, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'FN@0x2E1560(+-leave)' });
        } catch (e) { L({ k: 'arm-fail', n: 'fn', e: '' + e }); }

        try {
          Interceptor.attach(A(0x140A0D0), {
            onEnter: function () {
              c.av++;
              if (c.av <= 6) L({ k: 'AV-IN', n: c.av, tid: tid(), rcx: this.context.rcx.toString() });
            },
            onLeave: function () {
              c.avOut++;
              if (c.avOut <= 6) L({ k: 'AV-OUT', n: c.avOut, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'AssetValid@0x140A0D0' });
        } catch (e) { L({ k: 'arm-fail', n: 'av', e: '' + e }); }

        try {
          Interceptor.attach(A(0x343CF60), {
            onEnter: function () {
              c.tl++;
              if (c.tl <= 6) L({ k: 'TL-IN', n: c.tl, tid: tid(), rcx: this.context.rcx.toString() });
            },
            onLeave: function () {
              c.tlOut++;
              if (c.tlOut <= 6) L({ k: 'TL-OUT', n: c.tlOut, tid: tid(),
                rax: this.context.rax.toString() });
            }
          });
          L({ k: 'arm', n: 'ThreadLocal.Value@0x343CF60' });
        } catch (e) { L({ k: 'arm-fail', n: 'tl', e: '' + e }); }

        out.ok = true;
        out.note = 'armed117(0x2E1560内部)';
        out.log = globalThis.__L117;
        globalThis.__STAT117 = function () {
          return { fn: c.fn, fnOut: c.fnOut, av: c.av, avOut: c.avOut, tl: c.tl, tlOut: c.tlOut };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L117;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain117 = function () {
      var a = globalThis.__L117 || [];
      globalThis.__L117 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT117 ? globalThis.__STAT117() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
