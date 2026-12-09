// 阶段57：观测 ReceiveBuffer 跨包状态，验证「第二个包读错位置」假设
//
// 核心假设（本轮）：崩溃与 msgid 无关，是「同一连接第 2+ 个响应」累积堆损坏。
// 最可能：ReceiveBuffer 处理完第一帧后，StartPos/MsgLength 未正确前进，
// 第二帧从错误偏移解析，越界写坏堆。
//
// GameMsgRecvBuffer 布局（阶段22 确认）：
//   +0x10 m_Buffer, +0x18 RecvBytes, +0x1C MsgLength, +0x20 StartPos
//
// 观测点：receiveCallback_imp = 0x21FEE10
//   0x21FF2A1  mov [r8],edx      ; 写 RecvBytes（每次收包累加）
//   0x21FF33A  mov [rbx],r8d     ; 写 MsgLength（解析出帧长）
//   0x21FF3E0  lea r12d,[rbx-4]  ; 计算有效载荷长度
//
// 本探针：记录每次收包的 RecvBytes/MsgLength/StartPos 三元组，
//   看第一帧处理完后状态如何变化。
(function () {
  function apply(exportsObj) {
    exportsObj.arm57 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L57 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L57.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 收包累加点（写 RecvBytes 之前，r8 = &RecvBytes，edx = 新值）
        Interceptor.attach(A(0x21FF2A1), {
          onEnter: function () {
            try {
              var r8 = this.context.r8;         // &RecvBytes
              var buf = r8.sub(0x8);            // 回退到 GameMsgRecvBuffer 起点（RecvBytes 在 +0x18）
              var rec = {
                k: 'RECV',
                recvBytes: this.context.edx.toInt32(),
                msgLength: buf.add(0x1c).readS32(),
                startPos: buf.add(0x20).readS32()
              };
              L(rec);
            } catch (e) { L({ k: 'recv-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'RecvBytes 累加', rva: '0x21FF2A1' });

        // 帧长解析后（写 MsgLength 之前，r8d = 解析出的帧长，rbx = &MsgLength）
        Interceptor.attach(A(0x21FF33A), {
          onEnter: function () {
            try {
              var r8d = this.context.r8.toInt32();
              var rbx = this.context.rbx;        // &MsgLength
              var buf = rbx.sub(0x4);            // MsgLength 在 +0x1C
              var rec = {
                k: 'FRAME-LEN',
                msgLength: r8d,
                recvBytes: buf.add(0x18).readS32(),
                startPos: buf.add(0x20).readS32()
              };
              L(rec);
            } catch (e) { L({ k: 'len-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: '写 MsgLength', rva: '0x21FF33A' });

        out.ok = true;
        out.note = 'armed57';
        out.log = globalThis.__L57;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L57;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain57 = function () {
      var a = globalThis.__L57 || [];
      globalThis.__L57 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
