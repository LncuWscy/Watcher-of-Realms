// 阶段147：Connected 分支里的「连接时长」闸门 —— 0x21FE179 / cmp r15, 0x1c9ea90
//
// probe146 硬数据：
//   st   = 3902 次进入 state 读取点
//   hist = {0: 92, 1: 2, 2: 3808}     ← 绝大多数是 state==2 (Connected)
//   c2   = 2    只有 2 次进到 0x21FE06B（Connected 分支）
//   br   = 3900 却有 3900 次进 0x21FD971 ← 说明这 3900 次不是 Broken 分支
//
// 修正 probe146 的判读错误：0x21FD963 处 `mov ecx,[rax]` 之后，
// `sub ecx,1 / je` 用的是**状态减一**的比较，我原先按 state 原值报"C2 命中"是错的。
// 真正可靠的是 hist（state 原值直读）与本节新加的实测点。
//
// 静态控制流（dis_pe 直读，Connected 分支 0x21FE06B 内部）：
//   0x21FE160  call 0x2547F30                   取某种时间戳
//   0x21FE165  mov r15, rax
//   0x21FE168  movabs rax, 0x3fffffffffffffff
//   0x21FE172  and  r15, rax                    取低 62 位
//   0x21FE175  sub  r15, [rdi + 0x40]           ★ r15 = now - _lConnectStartTime
//   0x21FE179  cmp  r15, 0x1C9EA90
//   0x21FE180  jl   0x21FE556                   ★ 小于阈值 -> 直接跳过整个读数据段
//   0x21FE186  ... 构造异步读参数（System_Int32 装箱、0/1/2/3 四个 eq）
//   0x21FE2C9  ...
//   0x21FE325  mov byte ptr [rdi + 0x48], 1     _bConnectFailed = 1
//   0x21FE3A6  jmp 0x21FE556
//
// 0x1C9EA90 = 30010000 —— 若单位是 1/10000 秒则是 3001 秒；若单位是 tick 则是 3001 毫秒。
// 这个常量决定了「连上 4106 后要等多久才允许开始读」。
//
// 本探针挂 3 点（间距 >0x60）：
//   T160 0x21FE160  时间戳调用前         记录 [rdi+0x40] 起始时间
//   D175 0x21FE175  sub r15,[rdi+0x40]   之后读 r15 实际差值
//   J180 0x21FE180  jl 判定              记录是否走了跳过分支
//
// 判定：
//   D175 的 delta 是几十毫秒级 -> 常量单位与差值单位不匹配（数值远小于 30010000）,
//                                  客户端认为「连接时长不足」而永不读数据 → 必须让服务端等够时长
//   delta >= 30010000 且仍跳过 -> 分支判读有误，需重解
(function () {
  function apply(exportsObj) {
    exportsObj.arm147 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L147 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L147.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var ga = null;
      var c = { t160: 0, d175: 0, j180: 0, skip: 0, pass: 0 };
      var samples = [];   // {start, now, delta}
      var starts = [];    // 去重的 _lConnectStartTime

      var r64 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU64().toString(); } catch (e) {}
        return '?';
      };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① _lConnectStartTime 采样（在 call 0x2547F30 之前）
        try {
          Interceptor.attach(A(0x21FE160), {
            onEnter: function () {
              c.t160++;
              var self = this.context.rdi;
              var st = r64(self, 0x40);
              if (starts.indexOf(st) < 0 && starts.length < 8) starts.push(st);
              if (c.t160 <= 5) {
                L({ k: 'T160', n: c.t160, startTime: st, tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'T160@0x21FE160 (_lConnectStartTime)' });
        } catch (e) { L({ k: 'arm-fail', n: 't160', e: '' + e }); }

        // ② sub 之后的实际差值（0x21FE179 是 cmp，在其前读 r15）
        try {
          Interceptor.attach(A(0x21FE179), {
            onEnter: function () {
              c.d175++;
              var delta = '?';
              var dv = null;
              try {
                dv = this.context.r15;
                // 按无符号 64 位解释，再转 Number（差值在安全整数内）
                var lo = dv.and(0xffffffff).toUInt32 ? dv : dv;
                delta = new NativePointer(dv.toString()).toString();
                // 用 64 位运算：低 52 位足够表达毫秒/微秒差值
                var n = Number(dv.and(new NativePointer('0x000fffffffffffff')));
                delta = n;
              } catch (e) { delta = 'ERR ' + e; }
              if (samples.length < 12) samples.push(delta);
              var pass = (typeof delta === 'number') ? (delta >= 0x1c9ea90) : null;
              if (c.d175 <= 6) {
                L({ k: 'DELTA', n: c.d175, delta: delta,
                  threshold: 0x1c9ea90, wouldPass: pass, tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'D175@0x21FE179 (cmp r15,0x1C9EA90)' });
        } catch (e) { L({ k: 'arm-fail', n: 'd175', e: '' + e }); }

        // ③ 跳过分支入口（0x21FE556 = readData 之后的第一条指令，即被跳过时落点）
        try {
          Interceptor.attach(A(0x21FE180), {
            onEnter: function () {
              c.j180++;
              var f = 0;
              try { f = this.context.rflags ? 1 : 0; } catch (e) {}
              if (c.j180 <= 4) L({ k: 'J180', n: c.j180, note: 'jl 判定点', tid: tid() });
            }
          });
          L({ k: 'arm', n: 'J180@0x21FE180 (jl)' });
        } catch (e) { L({ k: 'arm-fail', n: 'j180', e: '' + e }); }

        out.ok = true;
        out.note = 'armed147(连接时长闸门)';
        out.log = globalThis.__L147;
        globalThis.__STAT147 = function () {
          return { t160: c.t160, d175: c.d175, j180: c.j180,
                   starts: starts.slice(0, 8), deltas: samples.slice(0, 12) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L147;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain147 = function () {
      var a = globalThis.__L147 || [];
      globalThis.__L147 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT147 ? globalThis.__STAT147() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
