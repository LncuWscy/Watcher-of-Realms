// 阶段153：底层 socket 写出一锤定音 —— ws2_32!send / WSASend 是否真写出字节
//
// probe151/152 硬数据：
//   flag1 = 2002   m_bNetConnectSuccess == 1
//   raw   = 36     SendGameRawDataWithSeqId 被调 36 次
//   wrt   = 36     NetTcpSocket.SendData 被调 36 次（一一对应）
//   ids   = [10101, 10007]   Net_Connect_CS(在线10101) + Exchange_SessionKey_CS(10007)
//
// 但服务端 4106 的 recv 从来没打出过任何字节，只有 "peer closed"。
// 必须在**系统调用层**确认：这些帧到底有没有离开进程。
//
// 三选一的判定：
//   ① send 被调用且写入 >0    -> 字节真的出去了，问题在服务端解析（帧头/加密/长度）
//   ② send 被调用但返回 <=0   -> 被 RST/阻塞挡住
//   ③ send 完全没被调用       -> SendData 内部被 BufferPool/窗口挡回，没到 OS
//
// 挂点（不同模块，无覆写风险）：
//   SEND   ws2_32!send
//   WSAS   ws2_32!WSASend（.NET Socket 常用 WSASend）
//   FIX    0x21FD985 强制同步读（保证链路在跑）
(function () {
  function apply(exportsObj) {
    exportsObj.arm153 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L153 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L153.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var FIX = !(fixMode === false || fixMode === 'false' || fixMode === 0 || fixMode === '0');

      var c = { fix: 0, send: 0, sendOk: 0, sendErr: 0, wsas: 0, wsasOk: 0 };
      var sendSizes = [];
      var wsasSizes = [];
      var hexSamples = [];
      var errCodes = {};

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① 强制同步读
        try {
          Interceptor.attach(A(0x21FD985), {
            onEnter: function () {
              var self = this.context.rdi;
              if (FIX && u8(self, 0x4e) === 0) {
                try { self.add(0x4e).writeU8(1); c.fix++; } catch (e) {}
              }
            }
          });
          L({ k: 'arm', n: 'FIX@0x21FD985', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'fix', e: '' + e }); }

        // ② ws2_32!send(s, buf, len, flags)
        var ws2 = null;
        try { ws2 = Process.getModuleByName('ws2_32.dll'); } catch (e) {
          try { ws2 = Process.getModuleByName('WS2_32.dll'); } catch (e2) {}
        }
        if (ws2) {
          var pSend = null;
          try { pSend = ws2.getExportByName('send'); } catch (e) {}
          if (pSend) {
            try {
              Interceptor.attach(pSend, {
                onEnter: function (args) {
                  this.__len = args[2].toInt32();
                  this.__buf = args[1];
                  this.__cnt = ++c.send;
                  var h = '';
                  try {
                    if (this.__len > 0 && this.__len <= 64) {
                      h = this.__buf.readByteArray(Math.min(this.__len, 32));
                    }
                  } catch (e) {}
                  if (this.__len && sendSizes.length < 30) sendSizes.push(this.__len);
                  this.__hex = '';
                  try {
                    if (h) {
                      var u8a = new Uint8Array(h);
                      var s = '';
                      for (var i = 0; i < u8a.length; i++) {
                        s += (u8a[i] < 16 ? '0' : '') + u8a[i].toString(16) + ' ';
                      }
                      this.__hex = s.trim();
                      if (hexSamples.length < 8) hexSamples.push(s.trim());
                    }
                  } catch (e) {}
                  if (this.__cnt <= 12) {
                    L({ k: 'SEND', n: this.__cnt, len: this.__len,
                      hex: this.__hex.slice(0, 100), tid: tid() });
                  }
                },
                onLeave: function (retval) {
                  var r = retval.toInt32();
                  if (r > 0) c.sendOk++;
                  else {
                    c.sendErr++;
                    var e = 0;
                    try { e = WSAGetLastError(); } catch (ex) {}
                    errCodes[r] = (errCodes[r] || 0) + 1;
                  }
                  if (c.sendOk + c.sendErr <= 12) {
                    L({ k: 'SEND-RET', n: c.sendOk + c.sendErr, ret: r });
                  }
                }
              });
              L({ k: 'arm', n: 'SEND@ws2_32!send' });
            } catch (e) { L({ k: 'arm-fail', n: 'send', e: '' + e }); }
          } else {
            L({ k: 'arm-fail', n: 'send-export-miss' });
          }

          // ③ WSASend
          var pWSAS = null;
          try { pWSAS = ws2.getExportByName('WSASend'); } catch (e) {}
          if (pWSAS) {
            try {
              Interceptor.attach(pWSAS, {
                onEnter: function (args) {
                  c.wsas++;
                  var len = -1;
                  try {
                    var pBufs = args[1];
                    len = pBufs.add(0).readU32();
                  } catch (e) {}
                  if (len >= 0 && wsasSizes.length < 30) wsasSizes.push(len);
                  if (c.wsas <= 12) L({ k: 'WSAS', n: c.wsas, len: len, tid: tid() });
                },
                onLeave: function (retval) {
                  if (retval.toInt32() === 0) c.wsasOk++;
                }
              });
              L({ k: 'arm', n: 'WSAS@ws2_32!WSASend' });
            } catch (e) { L({ k: 'arm-fail', n: 'wsas', e: '' + e }); }
          }
        } else {
          L({ k: 'arm-fail', n: 'ws2_32 module miss' });
        }

        out.ok = true;
        out.note = 'armed153(系统调用层写出) ' + (FIX ? 'FIX-ON' : 'OBSERVE');
        out.log = globalThis.__L153;
        globalThis.__STAT153 = function () {
          return { fix: c.fix, send: c.send, sendOk: c.sendOk, sendErr: c.sendErr,
                   wsas: c.wsas, wsasOk: c.wsasOk,
                   sizes: sendSizes.slice(0, 30), wsasSizes: wsasSizes.slice(0, 30),
                   hex: hexSamples.slice(0, 8), errs: errCodes };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L153;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain153 = function () {
      var a = globalThis.__L153 || [];
      globalThis.__L153 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT153 ? globalThis.__STAT153() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
