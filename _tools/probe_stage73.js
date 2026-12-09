// 阶段73：全量 RtlAllocateHeap/RtlFreeHeap 配对 —— 抓第二个 double-free
//
// p111 关键：RtlValidateHeap 两次 fail=0（没抓到损坏），但进程仍崩。
// 说明写坏发生在 free 之后的其他路径，且 RtlValidateHeap 可能没覆盖 IL2CPP 堆。
//
// 本探针 hook ntdll 底层 RtlAllocateHeap/RtlFreeHeap（RVA 0x2a9a0/0x24760），
// 覆盖所有堆分配器，做完整「分配-释放」配对。
//
// 关键：区分「地址复用」和「真 double-free」：
//   alloc 时地址进入 live 集合
//   free 时地址在 live → 正常释放，移出
//   free 时地址不在 live → 真 double-free（没重新分配就再次 free）
//
// 只记录 GameAssembly 调用方（降噪），抓真 double-free 的完整栈。
(function () {
  function apply(exportsObj) {
    var RTL_ALLOC_RVA = 0x2a9a0;
    var RTL_FREE_RVA = 0x24760;

    exportsObj.arm73 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L73 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L73.push(o); return o; };

      var ga = null;
      var live = {};          // 地址 -> { n, size }
      var allocCount = 0, normalFree = 0, trueDup = 0;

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

        // RtlAllocateHeap(heap, flags, size) -> ptr
        try {
          Interceptor.attach(nt.base.add(RTL_ALLOC_RVA), {
            onEnter: function (args) {
              this._fromGA = inGA(this.returnAddress);
              this._size = args[2];
            },
            onLeave: function (ret) {
              if (!this._fromGA) return;
              if (ret.isNull()) return;
              var key = ret.toString();
              if (live[key]) {
                live[key].n = (live[key].n || 0) + 1;
              } else {
                live[key] = { n: 1, size: this._size ? this._size.toInt32() : 0 };
                allocCount++;
                if (allocCount <= 20) L({ k: 'ALLOC', ptr: key, n: allocCount, size: live[key].size });
              }
            }
          });
          L({ k: 'arm', n: 'RtlAllocateHeap', rva: '0x2a9a0' });
        } catch (e) { L({ k: 'arm-fail', n: 'alloc', e: '' + e }); }

        // RtlFreeHeap(heap, flags, ptr) -> BOOL
        try {
          Interceptor.attach(nt.base.add(RTL_FREE_RVA), {
            onEnter: function (args) {
              if (!inGA(this.returnAddress)) return;
              var p = args[2];
              if (p.isNull()) return;
              var key = p.toString();
              if (live[key]) {
                delete live[key];
                normalFree++;
                if (normalFree <= 20) L({ k: 'FREE', ptr: key, n: normalFree });
              } else {
                trueDup++;
                var rec = { k: 'TRUE-DOUBLE-FREE', ptr: key, n: trueDup };
                try {
                  rec.bt = Thread.backtrace(this.context, Backtracer.FUZZY)
                    .slice(0, 14).map(tagAddr);
                } catch (e) {}
                L(rec);
              }
            }
          });
          L({ k: 'arm', n: 'RtlFreeHeap', rva: '0x24760' });
        } catch (e) { L({ k: 'arm-fail', n: 'free', e: '' + e }); }

        out.ok = true;
        out.note = 'armed73';
        out.log = globalThis.__L73;
        globalThis.__STAT73 = function () {
          return { alloc: allocCount, normalFree: normalFree, trueDup: trueDup,
                   live: Object.keys(live).length };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L73;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain73 = function () {
      var a = globalThis.__L73 || [];
      globalThis.__L73 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT73 ? globalThis.__STAT73() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
