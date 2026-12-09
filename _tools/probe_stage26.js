// 阶段26：在帧解析核心读实测值 —— 定位 cmdId=8 崩溃的真实成因
//
// 已确证（本轮及上轮）：
//   * 0x21FCFF0 HandleReturnMessage / 0x294EE30 RspProto.Unpack / 0x17ED9A0 / 0x2E51430
//     在崩溃批次里全部零命中 → 崩溃在帧解析阶段之前或之中。
//   * 0x21F6A30 (NetRawdataUnpacker.UnPackRawData) 也零命中 → 那条不是登录 socket 的路。
//   * receiveCallback_imp 内确实有 BitConverter.ToInt32 / NetworkToHostOrder，
//     位置 0x21FF2F4 / 0x21FF31D，属于「读帧头长度」这一段。
//
// 本探针读这些点的真实寄存器值：
//   Q1 帧头长度解析出来是多少？与缓冲区容量 [rax+0x18] 的关系如何？
//   Q2 长度不合法时是否走 0x220074D（错误分支）？
//   Q3 崩溃前最后进入的分支是哪一个？
//
// 全程只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm26 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L26 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L26.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var base = ga.base;
        var A = function (r) { return base.add(r); };

        // Q1: 帧头长度（NetworkToHostOrder 返回前）
        Interceptor.attach(A(0x21FF31D), {
          onEnter: function () {
            try {
              L({ k: 'len-parse', rawLen: this.context.ecx.toInt32() });
            } catch (e) {}
          },
          onLeave: function (ret) {
            try {
              L({ k: 'len-parsed', netLen: ret.toInt32(),
                  low24: (ret.toInt32() & 0xffffff) });
            } catch (e) {}
          }
        });

        // Q2: 长度写入对象 + 缓冲容量比较
        Interceptor.attach(A(0x21FF33A), {
          onEnter: function () {
            try {
              L({ k: 'len-store', val: this.context.r8d.toInt32() });
            } catch (e) {}
          }
        });

        Interceptor.attach(A(0x21FF363), {
          onEnter: function () {
            try {
              var need = this.context.ecx.toInt32();
              var cap = 0;
              try { cap = this.context.rax.add(0x18).readS32(); } catch (e) {}
              L({ k: 'len-check', need: need, capacity: cap,
                  tooBig: need >= cap });
            } catch (e) {}
          }
        });

        // 错误分支：长度超容量 / 数据不足
        ['0x220074D', '0x2200000'].forEach(function (rva) {
          try {
            Interceptor.attach(A(parseInt(rva, 16)), {
              onEnter: function () {
                L({ k: 'ERR-branch', at: rva });
              }
            });
            L({ k: 'arm', n: 'ERR-branch', rva: rva });
          } catch (e) {}
        });

        // 收尾/释放段（阶段11 崩溃栈 #9 落在这里）
        Interceptor.attach(A(0x21FF668), {
          onEnter: function () {
            try {
              L({ k: 'cleanup-668', rbp: this.context.rbp.toString() });
            } catch (e) {}
          }
        });

        // 是否走到了 RSA 解密（只有它成功才会有后续 Unpack）
        Interceptor.attach(A(0xCA0670), {
          onEnter: function () {
            try {
              L({ k: 'RSA-enter', startPos: this.context.rdx.toInt32(),
                  size: this.context.r8.toInt32() });
            } catch (e) {}
          },
          onLeave: function (ret) {
            try {
              var n = -1;
              if (!ret.isNull()) {
                try { n = ret.add(0x18).readS32(); } catch (e) {}
              }
              L({ k: 'RSA-ret', isNull: ret.isNull(), arrLen: n });
            } catch (e) {}
          }
        });

        out.ok = true;
        out.note = 'armed26';
        out.log = globalThis.__L26;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L26;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain26 = function () {
      var a = globalThis.__L26 || [];
      globalThis.__L26 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
