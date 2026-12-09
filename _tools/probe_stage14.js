// 阶段14：在 LoginGetBulletinCS 入口把回调槽清零，迫使它走「同步分支」。
//
// 反汇编依据（0xD3CE70 LoginGetBulletinCS）：
//   0xD3CED2  mov rax,[rip+0x4ad3457]     ; LoginUtility 类型对象
//   0xD3CED9  mov r8,[rax+0xb8]           ; 静态字段区
//   0xD3CEE0  add r8,0x10                 ; 槽 OnLoginGetBulletinCS（Action<bool>）
//   0xD3CEE4  mov [r8],rbx                ; 把回调存进去
//
// 而 HandleMessage（0xFD3660）侧：
//   0xFD3807  mov rax,[rip+0x483cb22]
//   0xFD380E  mov rcx,[rax+0xb8]
//   0xFD3815  mov rax,[rcx+0x10]          ; 读回调
//   0xFD3819  test rax,rax / jne 异步分支
//   0xFD3824  call 0x180D3D090            ; 空 -> 同步发起 CheckUpgrade
//
// 所以：**在 LoginGetBulletinCS 入口把槽写成 0，再让它自己执行**，
// 它会把 0 存进去，之后 HandleMessage 读到空 -> 走同步分支。
// 这比 replace 整个函数安全：不改变任何函数体，只清一个即将被覆盖的槽。
(function () {
  function apply(exportsObj) {
    exportsObj.arm14 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L14 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L14.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // LoginUtility 类型对象指针槽：由 0xFD3807 处的 rip 相对寻址直接算出。
        //   指令: 48 8B 05 22 CB 83 04   mov rax,[rip+0x483CB22]
        //   长度 7，rip 基准 = 0xFD3807+7 = 0xFD380E
        //   目标 RVA = 0xFD380E + 0x483CB22 = 0x5810330（落在 .data）
        //
        // 注意：arm 时机（~0.9s）该槽还是 null，il2cpp 类元数据未就绪。
        // 所以必须每次 onEnter 现场解引用，不能在 arm 时缓存。
        var SLOT_RVA = 0x5810330;
        var slot = A(SLOT_RVA);
        L({ k: 'slotbase', rva: '0x' + SLOT_RVA.toString(16), p: slot.toString() });

        // 在 LoginGetBulletinCS 入口清槽
        var cleared = 0;
        Interceptor.attach(A(0xD3CE70), {
          onEnter: function () {
            try {
              var cls = slot.readPointer();
              if (cls.isNull()) { L({ k: 'skip', why: 'cls 尚未初始化' }); return; }
              var statics = cls.add(0xb8).readPointer();
              if (statics.isNull()) { L({ k: 'skip', why: 'statics null' }); return; }
              var cur = statics.add(0x10).readPointer();
              if (!cur.isNull()) {
                statics.add(0x10).writePointer(ptr(0));
                cleared++;
                L({ k: 'clear', n: cleared, was: cur.toString(),
                    cls: cls.toString(), st: statics.toString() });
              } else {
                L({ k: 'already-null', n: cleared });
              }
            } catch (e) { L({ k: 'err', w: 'clear', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'LoginGetBulletinCS', rva: '0xD3CE70' });

        out.ok = true;
        out.note = 'armed14';
        out.log = globalThis.__L14;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L14;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain14 = function () {
      var a = globalThis.__L14 || [];
      globalThis.__L14 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
