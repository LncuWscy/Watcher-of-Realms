// 阶段131：发包被缓存的证据 —— TryGetSameCachedMsgID 返回值
//
// 阶段130 实测（interval 已补丁为 1）：
//   rdd=24   SendGameRawData 被调用 24 次（客户端确实在尝试发包）
//   sd=0     SendData 零命中
//   cmt=1664 CheckCachedMsgTimeout 高频
//   服务端 4106 仍 0 字节
//
// SendGameRawData(0x16D8440) 关键分支（静态）：
//   0x16D850E call 0x16D8E00  TryGetSameCachedMsgID(msgID, &seq)
//   0x16D8515 je 0x16D85B4    ★ 命中已有缓存 -> 直接返回，不发
//   0x16D851D call 0x2CF56B0
//   0x16D852C call 0x26F2C00
//   0x16D8566 call 0x30A8530
//   0x16D8591 call 0x2FCC9D0
//
// 判定：若 TryGetSameCachedMsgID 恒为 true，说明客户端把包判成"重复"塞进缓存
//       永远不真正发送 -> 服务端自然一个字节都收不到。
//
// 本探针挂 2 点（函数内相距 0xCF 字节，安全）：
//   CACHE  0x16D8515  缓存判定结果（读 al）
//   RAW    0x16D85B4  命中缓存后的提前返回点
(function () {
  function apply(exportsObj) {
    exportsObj.arm131 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L131 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L131.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { cache: 0, hit: 0, miss: 0, earlyRet: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D8515), {
            onEnter: function () {
              c.cache++;
              var al = this.context.rax.toInt32() & 0xff;
              if (al !== 0) c.hit++; else c.miss++;
              if (c.cache <= 10) L({ k: 'CACHE-CHK', n: c.cache, al: al,
                isHit: (al !== 0), tid: tid() });
            }
          });
          L({ k: 'arm', n: '缓存判定@0x16D8515' });
        } catch (e) { L({ k: 'arm-fail', n: 'cache', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D85B4), {
            onEnter: function () {
              c.earlyRet++;
              if (c.earlyRet <= 6) L({ k: 'EARLY-RET', n: c.earlyRet, tid: tid() });
            }
          });
          L({ k: 'arm', n: '提前返回@0x16D85B4' });
        } catch (e) { L({ k: 'arm-fail', n: 'ret', e: '' + e }); }

        out.ok = true;
        out.note = 'armed131(缓存判定)';
        out.log = globalThis.__L131;
        globalThis.__STAT131 = function () {
          return { cache: c.cache, hit: c.hit, miss: c.miss, earlyRet: c.earlyRet };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L131;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain131 = function () {
      var a = globalThis.__L131 || [];
      globalThis.__L131 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT131 ? globalThis.__STAT131() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
