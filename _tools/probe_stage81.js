// 阶段81：动态 dump 被释放堆块内容，找越界写痕迹
//
// 静态堆遍历受阻（Windows 10 编码堆），改用动态：
// 在 RtlFreeHeap onEnter dump 堆块 header + 前 N 字节内容。
//
// Windows 10 堆块（LFH）的 header 可能编码，但块内容（用户数据区）是明文。
// 越界写会污染相邻块的内容或 header。
//
// 本探针：
//   1. 记录每个被释放块的 user_ptr、size（从 header 解出）、前 64 字节内容
//   2. 只记录 GameAssembly 调用方（降噪）
//   3. 找「内容异常」的块：大量 0x41/0x42 等填充、或非 ASCII 可打印字符
//
// 关键：越界写的内容往往可识别（字符串、指针、结构），能反推来源。
(function () {
  function apply(exportsObj) {
    exportsObj.arm81 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L81 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L81.push(o); return o; };

      var ga = null;
      var dumpCount = 0;

      function inGA(p) {
        try {
          if (!p || p.isNull()) return false;
          return p.compare(ga.base) >= 0 && p.compare(ga.base.add(ga.size)) < 0;
        } catch (e) { return false; }
      }

      function tagAddr(f) {
        try {
          var m = Process.findModuleByAddress(f);
          return m ? m.name + '+0x' + f.sub(m.base).toInt32().toString(16) : f.toString();
        } catch (e) { return '?'; }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var nt = Process.getModuleByName('ntdll.dll');

        // 找 RtlFreeHeap
        var freeFn = null;
        nt.enumerateExports().forEach(function (e) {
          if (e.name === 'RtlFreeHeap') freeFn = e.address;
        });
        if (!freeFn) {
          out.note = 'RtlFreeHeap not found';
          out.log = globalThis.__L81;
          return JSON.stringify(out);
        }
        L({ k: 'arm', n: 'RtlFreeHeap', addr: freeFn.toString() });

        Interceptor.attach(freeFn, {
          onEnter: function (args) {
            if (!inGA(this.returnAddress)) return;
            var p = args[2];
            if (p.isNull()) return;
            dumpCount++;
            try {
              // header = p - 0x10（可能编码，但尝试读）
              var hdr = p.sub(0x10);
              var hdrBytes = hdr.readByteArray(16);
              var hdrArr = Array.prototype.map.call(
                new Uint8Array(hdrBytes),
                function (b) { return ('0' + b.toString(16)).slice(-2); }).join(' ');

              // 内容前 64 字节
              var content = p.readByteArray(64);
              var contentArr = Array.prototype.map.call(
                new Uint8Array(content),
                function (b) { return ('0' + b.toString(16)).slice(-2); }).join(' ');

              // 检测异常：大量重复字节、或非 ASCII
              var contentStr = '';
              try {
                var raw = p.readUtf8String(32);
                if (raw) contentStr = raw;
              } catch (e) {}

              // 记录前 30 个（降噪）
              if (dumpCount <= 30) {
                var rec = { k: 'FREE-DUMP', ptr: p.toString(), n: dumpCount };
                rec.hdr = hdrArr;
                rec.content = contentArr;
                if (contentStr) rec.str = contentStr;
                L(rec);
              }

              // 检测可疑块：header 前 8 字节全 0（可能是越界写抹掉）
              var first8 = hdrArr.substring(0, 23);
              if (/^00 00 00 00 00 00 00 00/.test(hdrArr)) {
                if (dumpCount <= 50) {
                  L({ k: 'SUSPECT-ZERO-HDR', ptr: p.toString(), n: dumpCount,
                      content: contentArr });
                }
              }
            } catch (e) {
              if (dumpCount <= 5) L({ k: 'dump-err', ptr: p.toString(), e: '' + e });
            }
          }
        });

        out.ok = true;
        out.note = 'armed81';
        out.log = globalThis.__L81;
        globalThis.__STAT81 = function () { return { dump: dumpCount }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L81;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain81 = function () {
      var a = globalThis.__L81 || [];
      globalThis.__L81 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT81 ? globalThis.__STAT81() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
