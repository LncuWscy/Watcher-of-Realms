// 阶段24：单点验证 —— cmdId=8 的响应到底有没有进 MessageHandler<GetBulletin_SC>.HandleMessage
//
// 背景（本轮已确认的硬事实）：
//   * 崩在 0x21FD3C6（HandleReturnMessage 调用派发委托之前）之前，
//     即崩溃发生在「帧层/RspProto.Unpack」这一段，msgi=8 从未到达 Unpack。
//     证据：p30_repro.log 中 cmdId=8 从未出现 [Rsp]，进程 4.2s 退出。
//   * 存活样本 p29 中 cmdId=8 完整走完 RspProto.Unpack + DisPatch，
//     且 ecxMsgId=8 在 DisPatch.DisPatchSdpRet<LoginTcpSocket> 出现两次。
//   * script.json 权威元数据：0x17ED9A0 == MessageHandler<Cmd_Login_GetBulletin_SC>.HandleMessage
//     （Slot 4，泛型实例，与 GetZone / UpdateDeviceToken 共用同一地址，函数体内没有 msgid 分支）。
//
// 本探针只回答一个问题：
//    在正常（会崩）的环境里，进入 0x17ED9A0 之前程序是否已经死在别的点？
// 用「最小侵入」方式：只挂 0x17ED9A0 与 0x2E51430 两个点，其余全关，
// 避免阶段23 那种一次挂 5 个点带来的时序扰动嫌疑。
(function () {
  function apply(exportsObj) {
    exportsObj.arm24 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L24 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L24.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 唯一关注点：GetBulletin_SC 的泛型 Slot4
        Interceptor.attach(A(0x17ED9A0), {
          onEnter: function (args) {
            var rec = { k: 'MH-enter' };
            try {
              rec.this_ = args[0].toString();
              rec.rdx = args[1].toString();
              rec.msgid = args[1].readS32();
              // 值拷贝范围是 rbx[0..0x40]，先验可读性
              var b = new Uint8Array(args[1].readByteArray(0x40));
              rec.rdx_ok = true;
              rec.rdx_head = b[0].toString(16) + ' ' + b[1].toString(16) + ' ' + b[2].toString(16) + ' ' + b[3].toString(16);
            } catch (e) { rec.err = '' + e; }
            L(rec);
          }
        });
        L({ k: 'arm', n: '0x17ED9A0', desc: 'MessageHandler<GetBulletin_SC>.HandleMessage (Slot4)' });

        // 对照：业务 Unpack（如果它先于 0x17ED9A0 被调用，说明已过派发）
        Interceptor.attach(A(0x2E51430), {
          onEnter: function () { L({ k: 'UNPACK-enter' }); }
        });
        L({ k: 'arm', n: '0x2E51430', desc: 'GetBulletin_SC.Unpack (Slot5)' });

        out.ok = true;
        out.note = 'armed24';
        out.log = globalThis.__L24;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L24;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain24 = function () {
      var a = globalThis.__L24 || [];
      globalThis.__L24 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
