// 阶段20：直接观测 InitGameServer 里 IndexOf 的真实返回值。
//
// 0xFD17E0  lea rcx,[r12+0x48]     ; vConnServer
// 0xFD17E5  call 0x180289C10       ; IndexOf(list, ":")
// 0xFD17EA  test eax,eax
// 0xFD17EC  jle 0x180FD1A8D        ; <=0 -> fallback（跳过端口解析）
//
// 只要拿到 eax 的真实值，就能判定：
//   = -1  -> 列表为空或没找到 ':'（我方字节没被正确解出）
//   =  0  -> 找到了但位置是 0（不可能，字符串以 ip 开头）
//   >  0  -> 正常，问题在别处
//
// 同时把 r12+0x48 处的 XList 结构 dump 出来，看 count 和 data 指针是否正常。
// XList 布局（从 0x16cd6b9 的用法推断）：
//   +0x10 data 指针 / +0x18 count / +0x20 某计数
(function () {
  function apply(exportsObj) {
    exportsObj.arm20 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L20 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L20.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0xFD17E5), {
          onEnter: function (args) {
            // args[0] = rcx = &vConnServer（x64 第一个整型参数）
            try {
              var lst = args[0];
              this.lst = lst;
              var d = {}, ok = true;
              for (var o = 0; o <= 0x28; o += 8) {
                try { d['0x' + o.toString(16)] = lst.add(o).readPointer().toString(); }
                catch (e) { ok = false; }
              }
              var extra = '';
              try {
                var arr = lst.add(0x10).readPointer();
                if (!arr.isNull()) extra = 'len@0x18=' + arr.add(0x18).readU32();
              } catch (e) {}
              L({ k: 'vConnServer-list', fields: d, extra: extra, readOk: ok });
            } catch (e) { L({ k: 'err', w: 'list', e: '' + e }); }
          },
          onLeave: function (ret) {
            L({ k: 'IndexOf-ret', v: ret.toInt32() });
          }
        });
        L({ k: 'arm', n: 'InitGameServer.IndexOf', rva: '0xFD17E5' });

        // 同时给 fallback 打点，确认是否走了它
        try {
          Interceptor.attach(A(0xFD1A8D), {
            onEnter: function () { L({ k: 'FALLBACK', note: 'IndexOf<=0，跳过端口解析' }); }
          });
        } catch (e) {}

        // 正常分支：端口写入点 0xFD1A00，此时 ebx 已是 int.Parse 的结果
        try {
          Interceptor.attach(A(0xFD1A00), {
            onEnter: function (args) {
              var v = 0;
              try { v = this.context.rbx.toInt32(); } catch (e) {}
              L({ k: 'SET-PORT', port: v });
            }
          });
        } catch (e) {}

        out.ok = true;
        out.note = 'armed20';
        out.log = globalThis.__L20;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L20;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain20 = function () {
      var a = globalThis.__L20 || [];
      globalThis.__L20 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
