// 阶段13：验证「msgid=8 的 handler 注册项类型元数据无效」这一猜想。
//
// 依据（阶段12 崩溃栈）：
//   #12 0xec7070 集合枚举循环（MoveNext = 0x15ce130，IsInst = 0x24f420）
//   #11 0x16cd6fd 数组元素遍历（count = [r15+0x20]，元素 = [rsi+rax]）
//   #10 0x21fdb29 IsInst 类型比较后的字节检查
//   #9  0x21ff668（empty 载荷时多出的一层）
// 共同点：都在「按 msgid 找到 handler -> 检查它的类型 -> 调用」这条路上。
//
// 本探针不猜，直接：
//   A. 记录 0xEC7070 每次迭代枚举到的元素（指针 + 前 0x60 字节），
//      对比 msgid=2 与 msgid=8 两次分发的差异。
//   B. 在 0x24F420（IsInst）记录「被检查对象」与「目标类型」，看哪个为 null。
(function () {
  function apply(exportsObj) {
    exportsObj.arm13 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L13 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L13.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ---------- A. 枚举循环 ----------
        // 0xEC7070: 循环体入口。rsi 指向结果位，rbp+0x30 是当前元素。
        try {
          Interceptor.attach(A(0xEC7070), {
            onEnter: function () {
              var el = null;
              try { el = this.context.rbp.add(0x30).readPointer(); } catch (e) {}
              var dump = '';
              try {
                if (el && !el.isNull()) {
                  dump = hexdump(el, { length: 0x40, ansi: false });
                }
              } catch (e) { dump = 'readerr'; }
              L({ k: 'enum', el: el ? el.toString() : 'null', dump: dump });
              // 记录迭代次数，防止无限循环刷屏
              globalThis.__EN = (globalThis.__EN || 0) + 1;
            }
          });
        } catch (e) { L({ k: 'err', w: 'enum', e: '' + e }); }

        // ---------- B. IsInst ----------
        // 0x24F420(obj, targetType, ...) -> rdx = 目标类型, r8 = 对象
        try {
          Interceptor.attach(A(0x24F420), {
            onEnter: function (args) {
              var obj = args[2];
              var typ = args[1];
              var onull = obj.isNull(), tnull = typ.isNull();
              // 只记「有一个为 null」的情况，以及前 40 次正常情况
              globalThis.__II = (globalThis.__II || 0) + 1;
              if (onull || tnull || globalThis.__II <= 40) {
                var info = '';
                try {
                  if (!tnull) info = 'type.kind=' + typ.add(0x126).readU16();
                } catch (e) { info = 'typeerr'; }
                L({ k: 'isinst', obj: obj.toString(), typ: typ.toString(),
                    onull: onull, tnull: tnull, info: info, n: globalThis.__II });
              }
            }
          });
        } catch (e) { L({ k: 'err', w: 'isinst', e: '' + e }); }

        out.ok = true;
        out.note = 'armed13';
        out.log = globalThis.__L13;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L13;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain13 = function () {
      var a = globalThis.__L13 || [];
      globalThis.__L13 = [];
      return JSON.stringify({ log: a });
    };

    exportsObj.reset13 = function () {
      globalThis.__L13 = [];
      globalThis.__EN = 0;
      globalThis.__II = 0;
      return JSON.stringify({ ok: true });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
