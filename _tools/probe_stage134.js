// 阶段134：闸三定性 —— 缓存字典为什么在窗口看来是空的
//
// 已确立（probe130~133，interval 已补丁为 1 秒）：
//   SendGameRawData 把消息写入 SortedDictionary<uint, CachedMessage>（0x16D88C5）
//   CheckSendMsgWindow 每秒检查 1667 次（win=1667），但窗口内发送 0 次（wsend=0）
//   窗口内发送前有 3 个判定：
//     0x16D5C18  cmp ebx, 5            ; ebx = 窗口计数?（MSG_SEND_WINDOW_SIZE=5）
//     0x16D5C1B  jl 0x16D5AC0          ; ebx < 5 -> 跳到另一条路
//     0x16D5D7E  call Dictionary.Enumerator.MoveNext
//     0x16D5D85  je 0x16D5F04          ; MoveNext=false（字典空）-> 跳过发送
//     0x16D5E2A  call SendGameRawDataWithSeqId   ; 真正发送
//
// 三种可能：
//   A. ebx 语义（窗口已满/未满）导致走 0x16D5AC0 分支，压根没到 MoveNext
//   B. MoveNext 返回 false（字典真空）
//   C. 走到了但中途另一道门拦住
//
// 本探针挂 2 点（相距 0x166 字节，安全）：
//   WCHK  0x16D5C18  cmp ebx,5   读 ebx
//   MOVE  0x16D5D7E  MoveNext 前 读枚举器 this 指针
// 并在 MoveNext 返回点读 al，判定字典是否为空。
(function () {
  function apply(exportsObj) {
    exportsObj.arm134 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L134 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L134.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { wchk: 0, move: 0, moveTrue: 0, moveFalse: 0 };
      var ebxVals = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // cmp ebx, 5
        try {
          Interceptor.attach(A(0x16D5C18), {
            onEnter: function () {
              c.wchk++;
              var ebx = this.context.rbx.toInt32();
              if (ebxVals.length < 20) ebxVals.push(ebx);
              if (c.wchk <= 8) L({ k: 'WCHK', n: c.wchk, ebx: ebx, tid: tid() });
            }
          });
          L({ k: 'arm', n: '窗口计数@0x16D5C18' });
        } catch (e) { L({ k: 'arm-fail', n: 'wchk', e: '' + e }); }

        // MoveNext 调用点
        try {
          Interceptor.attach(A(0x16D5D7E), {
            onEnter: function () {
              c.move++;
              if (c.move <= 8) L({ k: 'MOVENEXT', n: c.move, tid: tid(),
                rcx: this.context.rcx.toString() });
            }
          });
          L({ k: 'arm', n: 'MoveNext@0x16D5D7E' });
        } catch (e) { L({ k: 'arm-fail', n: 'move', e: '' + e }); }

        // MoveNext 返回点（0x16D5D83 test al,al）
        try {
          Interceptor.attach(A(0x16D5D83), {
            onEnter: function () {
              var al = this.context.rax.toInt32() & 0xff;
              if (al !== 0) c.moveTrue++; else c.moveFalse++;
              if ((c.moveTrue + c.moveFalse) <= 8) L({ k: 'MOVE-RET', al: al,
                hasEntry: (al !== 0), tid: tid() });
            }
          });
          L({ k: 'arm', n: 'MoveNext返回@0x16D5D83' });
        } catch (e) { L({ k: 'arm-fail', n: 'moveret', e: '' + e }); }

        out.ok = true;
        out.note = 'armed134(闸三定性)';
        out.log = globalThis.__L134;
        globalThis.__STAT134 = function () {
          return { wchk: c.wchk, move: c.move, moveTrue: c.moveTrue,
                   moveFalse: c.moveFalse, ebxSamples: ebxVals.slice(0, 20) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L134;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain134 = function () {
      var a = globalThis.__L134 || [];
      globalThis.__L134 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT134 ? globalThis.__STAT134() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
