// 阶段11：抓 0xc0000374 之前最后一次分配/释放，定位堆损坏点。
// 思路：不猜 Unpack 哪一步错，而是记录「我方回包之后」客户端做了什么分配，
// 以及在崩溃前最后几步调用的是谁。
//
// 关键点（反汇编实证）：
//   0x5f08a0  MessageHandler 的对象池 Get：lock cmpxchg [rsi+8]
//   0x5f08fe  mov ecx,0x38 / call 0x180630028   -> 分配 0x38 字节
//   0x5f0916  mov qword [rax+8], -1              -> 引用计数 -1（未持有）
//   0x5f091e  mov dword [rax+0x10], 1            -> 计数 1
// 若 Cmd_Login_GetBulletin_SC 的真实大小不是 0x38，这里就是越界写。
(function () {
  function apply(exportsObj) {
    exportsObj.arm11 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L11 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L11.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (rva) { return ga.base.add(rva); };

        // 1) 分配器：记录大小与返回地址，盯住 0x38 附近
        try {
          Interceptor.attach(A(0x630028), {
            onEnter: function (args) {
              this.sz = args[0].toInt32();
              this.ra = this.returnAddress.sub(ga.base).toInt32();
            },
            onLeave: function (ret) {
              if (this.sz >= 0x30 && this.sz <= 0x130) {
                L({ k: 'alloc', sz: this.sz, ra: '0x' + this.ra.toString(16),
                    p: ret.toString() });
              }
            }
          });
        } catch (e) { L({ k: 'err', w: 'alloc', e: '' + e }); }

        // 2) 对象池 Get（0x5f08a0）与归还
        try {
          Interceptor.attach(A(0x5F08A0), {
            onEnter: function (args) { this.pool = args[0].toString(); },
            onLeave: function (ret) { L({ k: 'pool-get', pool: this.pool, r: ret.toString() }); }
          });
        } catch (e) { L({ k: 'err', w: 'pool', e: '' + e }); }

        // 3) 我方回包触发的三个入口：全量打点，确定崩溃发生在哪一步之后
        ['0x2E51430:unpack', '0x17ED9A0:tmpl', '0xFD3660:handle',
         '0x2E516A0:dispose'].forEach(function (s) {
          var p = s.split(':');
          try {
            var addr = A(parseInt(p[0], 16));
            Interceptor.attach(addr, {
              onEnter: function () { L({ k: 'enter', n: p[1] }); },
              onLeave: function () { L({ k: 'leave', n: p[1] }); }
            });
          } catch (e) { L({ k: 'err', w: p[1], e: '' + e }); }
        });

        // 4) 堆校验：进程起来后每秒对已知指针做一次合理性检查（防御性，不阻断）
        //    真正触发 HEAP_CORRUPTION 的是 ntdll 在 Free/Realloc 时的检测，
        //    所以这里只标记「最后一次成功的 UNPACK 之后 N 毫秒」用于对时。

        out.ok = true;
        out.note = 'armed11';
        out.log = globalThis.__L11;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L11;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain11 = function () {
      var a = globalThis.__L11 || [];
      globalThis.__L11 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
