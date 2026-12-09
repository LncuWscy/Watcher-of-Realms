// 阶段231：SystemData 字段偏移的真实基准
//
// 【疑点】
//   probe230 在 static_fields 上按 +0x210/+0x211/+0x212 读，得到
//   483 个零 + 大量 8 字节指针模式（64 79 228 33 146 1 重复出现）。
//   而 dump.cs 说 m_bEnableBlockRead 在 +0x10 —— 读出来 offset 12/14 确实是 1，
//   与「m_bDefaultLanVoice(0xC)/m_bSyncReadOn(0xD)」不符。
//
//   => 说明 static_fields 的基址找对了，但**字段偏移不是 dump.cs 里的那几个**，
//      而是 il2cpp 运行时按类内布局重排的。
//
// 【本探针】
//   在已知会被写的地方下断点，看它到底写哪个偏移：
//     · m_bEnableBlockRead 在阶段63 已确认走 0x21FD985 处 [rdi+0x4E]
//       （那是 SocketBase 实例字段，不是 SystemData 静态字段，两者不同）
//     · m_bGameConnected 应该在 OnGameSocketConnect 成功时被置 1
//       候选位置：0x16D40CC  mov byte ptr [rax + 0x1c], 1
//
//   因此本探针：
//   ① 挂 0x16D40CC，读 rax+0x1c 前后的值，确认它写的是哪个对象
//   ② 在 SystemData.static_fields 上按 0x19~0x30 范围扫，找「1 字节且会变化」的位置
(function () {
  function apply(exportsObj) {
    exportsObj.arm231 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L231 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L231.push(o); return o;
      };
      var done = false;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        var klass = A(0x582FBB0).readPointer();
        var sf = klass.add(0xb8).readPointer();

        // ① 在典型「握手完成」点快照 0x00~0x80 的字节
        Interceptor.attach(A(0x16D40CC), {
          onEnter: function () {
            if (done) return;
            done = true;
            var obj = this.context.rax;
            var region = [];
            for (var off = 0; off < 0x80; off++) {
              var v = -1;
              try { v = obj.add(off).readU8(); } catch (e) { continue; }
              if (v !== 0) region.push(off + '=' + v);
            }
            // 同时快照 static_fields 低地址区
            var sfr = [];
            for (var o2 = 0; o2 < 0x60; o2++) {
              var v2 = -1;
              try { v2 = sf.add(o2).readU8(); } catch (e) { continue; }
              if (v2 !== 0) sfr.push(o2 + '=' + v2);
            }
            L({ k: 'SNAP', objReg: region.slice(0, 40),
                sfReg: sfr.slice(0, 40) });
          }
        });
        L({ k: 'arm', n: 'SNAP@0x16D40CC (m_bGameConnected 置位点)' });

        out.ok = true;
        out.note = 'armed231(字段偏移校准)';
        out.log = globalThis.__L231;
        globalThis.__STAT231 = function () { return { done: done }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L231;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain231 = function () {
      var a = globalThis.__L231 || [];
      globalThis.__L231 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT231 ? globalThis.__STAT231() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
