// 阶段103：委托函数入口直接返回 0 —— 最终绕过 sExt 解析卡死
//
// 根因（阶段55 铁证）：m_ParseLoginCheckUpgradeExtFunc 委托
//   = <PackLoginCheckUpgradeExt>b__33_0（0x1594DC0），处理 sExt 时卡死。
//
// 本探针 hook 委托函数入口 0x1594DC0，直接把 rax=0、rip=返回地址，
// 跳过整个 sExt 解析，让 HandleMessage 继续到 CheckForceUpdate → InitGameServer。
//
// 签名：Func<StringWrapper,int>，返回 int（rax），参数 StringWrapper（rdx）。
// 返回 0 表示 sExt 解析无结果，符合「扩展字段可选」语义。
(function () {
  function apply(exportsObj) {
    exportsObj.arm103 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L103 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L103.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var hit = 0, skipped = 0, initGameHit = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 委托函数入口
        Interceptor.attach(A(0x1594DC0), {
          onEnter: function () {
            hit++;
            var rec = { k: 'EXT-FUNC', n: hit };
            if (FIX) {
              // 返回 0：rax=0，rip=返回地址
              this.context.rax = ptr(0);
              this.context.rip = this.returnAddress;
              skipped++;
              rec.skipped = true;
            }
            if (hit <= 8) L(rec);
          }
        });
        L({ k: 'arm', n: '跳过sExt解析@0x1594DC0', rva: '0x1594dc0', fix: FIX });

        // InitGameServer 调用点观测
        try {
          Interceptor.attach(A(0xFD2A60), {
            onEnter: function () {
              initGameHit++;
              if (initGameHit <= 5) L({ k: 'INITGAME', n: initGameHit });
            }
          });
          L({ k: 'arm', n: 'InitGameServer@0xFD2A60', rva: '0xfd2a60' });
        } catch (e) { L({ k: 'arm-fail', n: 'initgame', e: '' + e }); }

        // CheckForceUpdate 观测
        var cfuHit = 0;
        try {
          Interceptor.attach(A(0xFD2832), {
            onEnter: function () {
              cfuHit++;
              var al = this.context.rax.toInt32() & 0xff;
              if (cfuHit <= 5) L({ k: 'CFU-RET', n: cfuHit, al: al });
            }
          });
          L({ k: 'arm', n: 'CheckForceUpdate后@0xFD2832', rva: '0xfd2832' });
        } catch (e) { L({ k: 'arm-fail', n: 'cfu', e: '' + e }); }

        out.ok = true;
        out.note = 'armed103 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L103;
        globalThis.__STAT103 = function () { return { hit: hit, skipped: skipped, initGameHit: initGameHit, cfuHit: cfuHit }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L103;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain103 = function () {
      var a = globalThis.__L103 || [];
      globalThis.__L103 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT103 ? globalThis.__STAT103() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
