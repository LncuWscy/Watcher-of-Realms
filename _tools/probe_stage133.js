// 阶段133：缓存窗口刷出验证 —— 消息进了缓存，但有没有被取出真正发送
//
// 已确立（probe130~132 + 静态反汇编）：
//   SendGameRawData(0x16D8440) 内部：
//     0x16D850E  TryGetSameCachedMsgID
//     0x16D8515  je 0x16D85B4          al==0(未命中) -> 继续
//     0x16D851B~ 0x16D8591             al!=0(命中)   -> FormatUInt32+Concat+LogError, ret
//     0x16D86F4  call 0x16D7A20        SendGameRawDataWithSeqId（回放分支）
//     0x16D8880  Time.realtimeSinceStartup
//     0x16D88C5  SortedDictionary<uint,CachedMessage>.set_Item   ★ 写进缓存
//   => SendGameRawData 实际把消息塞进缓存窗口，并不直接落 socket。
//
// 真正把缓存刷出 socket 的是 CheckSendMsgWindow(0x16D5740)：
//   0x16D5E2A  call 0x16D7A20  SendGameRawDataWithSeqId   ★ 窗口内真正发送
//   0x16D5E7F  call 0x25B7BB0  set_Item（更新缓存条目状态）
//
// probe132 实测：send=1, seqdIn=1, seqdOut=1（其中 seqd 是 SendGameRawData 内部那次调用）
// 服务端仍 0 字节 => 需要确认 CheckSendMsgWindow 是否被执行、是否发出。
//
// 本探针挂 3 点：
//   WIN   0x16D5740  CheckSendMsgWindow 入口
//   WSEND 0x16D5E2A  窗口内真正发送
//   CMT   0x16D5F80  CheckCachedMsgTimeout
(function () {
  function apply(exportsObj) {
    exportsObj.arm133 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L133 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L133.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { win: 0, wsend: 0, cmt: 0 };
      var seqdDetail = { in: 0, out: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D5740), {
            onEnter: function () {
              c.win++;
              if (c.win <= 5) L({ k: 'WIN', n: c.win, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'CheckSendMsgWindow@0x16D5740' });
        } catch (e) { L({ k: 'arm-fail', n: 'win', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D5E2A), {
            onEnter: function () {
              c.wsend++;
              if (c.wsend <= 8) L({ k: 'WIN-SEND', n: c.wsend, tid: tid() });
            }
          });
          L({ k: 'arm', n: '窗口内发送@0x16D5E2A' });
        } catch (e) { L({ k: 'arm-fail', n: 'wsend', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D5F80), {
            onEnter: function () { c.cmt++; if (c.cmt <= 4) L({ k: 'CMT', n: c.cmt, tid: tid() }); }
          });
          L({ k: 'arm', n: 'CheckCachedMsgTimeout@0x16D5F80' });
        } catch (e) { L({ k: 'arm-fail', n: 'cmt', e: '' + e }); }

        out.ok = true;
        out.note = 'armed133(缓存窗口刷出)';
        out.log = globalThis.__L133;
        globalThis.__STAT133 = function () { return { win: c.win, wsend: c.wsend, cmt: c.cmt }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L133;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain133 = function () {
      var a = globalThis.__L133 || [];
      globalThis.__L133 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT133 ? globalThis.__STAT133() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
