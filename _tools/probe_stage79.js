// 阶段79：free 前读堆块 header，当场抓被写坏的块
//
// 崩溃 = RtlFreeHeap 检测到堆损坏（0xc0000374 @ ntdll+0xff349）。
// 关键：损坏发生在 free 之前，free 只是「触发检测」。
//
// Windows x64 堆块布局（HEAP_ENTRY）：
//   user_ptr = entry + 0x10
//   entry+0x00: Size (2B, 单位 16B, 可能 XOR 编码)
//   entry+0x02: Flags (1B)
//   entry+0x03: SmallTagIndex (1B)
//
// 本探针在 RtlFreeHeap onEnter 读 [ptr-0x10] 的 16 字节 header，
// 校验 Size 是否合理（1..0x7F00）。若 Size 超界或 Flags 异常，
// 说明该块在 free 之前已被越界写坏 —— 立即抓完整调用栈，
// 这就是「写坏堆的现场」（写坏者已经执行完，但被写坏的块还在）。
//
// 同时记录每次 free 的 header，用于对比正常块 vs 损坏块。
(function () {
  function apply(exportsObj) {
    var RTL_FREE_RVA = 0x24760;

    exportsObj.arm79 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L79 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L79.push(o); return o; };

      var ga = null;
      var freeCount = 0, corruptCount = 0;

      function tagAddr(f) {
        try {
          var m = Process.findModuleByAddress(f);
          return m ? m.name + '+0x' + f.sub(m.base).toInt32().toString(16) : f.toString();
        } catch (e) { return '?'; }
      }

      function inGA(p) {
        try {
          if (!p || p.isNull()) return false;
          return p.compare(ga.base) >= 0 && p.compare(ga.base.add(ga.size)) < 0;
        } catch (e) { return false; }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var nt = Process.getModuleByName('ntdll.dll');

        try {
          Interceptor.attach(nt.base.add(RTL_FREE_RVA), {
            onEnter: function (args) {
              if (!inGA(this.returnAddress)) return;
              var p = args[2];
              if (p.isNull()) return;
              freeCount++;
              try {
                // 读 header（ptr - 0x10）
                var hdr = p.sub(0x10);
                var raw = hdr.readByteArray(16);
                var size = hdr.readU16();
                var flags = hdr.add(2).readU8();
                // 校验 Size（合理范围 1..0x7F00，即 16B..~512KB）
                if (size === 0 || size > 0x7F00) {
                  corruptCount++;
                  var rec = {
                    k: 'CORRUPT-HEADER', ptr: p.toString(), size: '0x' + size.toString(16),
                    flags: '0x' + flags.toString(16), n: corruptCount
                  };
                  try {
                    rec.hdr = Array.prototype.map.call(
                      new Uint8Array(raw), function (b) { return ('0' + b.toString(16)).slice(-2); }).join(' ');
                  } catch (e) {}
                  try {
                    rec.bt = Thread.backtrace(this.context, Backtracer.FUZZY)
                      .slice(0, 16).map(tagAddr);
                  } catch (e) {}
                  L(rec);
                }
              } catch (e) {
                // 读 header 失败 = 可能本身就是野指针
                corruptCount++;
                L({ k: 'BAD-PTR', ptr: p.toString(), e: '' + e, n: corruptCount });
              }
            }
          });
          L({ k: 'arm', n: 'RtlFreeHeap(header校验)', rva: '0x24760' });
        } catch (e) { L({ k: 'arm-fail', n: 'free', e: '' + e }); }

        out.ok = true;
        out.note = 'armed79';
        out.log = globalThis.__L79;
        globalThis.__STAT79 = function () { return { free: freeCount, corrupt: corruptCount }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L79;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain79 = function () {
      var a = globalThis.__L79 || [];
      globalThis.__L79 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT79 ? globalThis.__STAT79() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
