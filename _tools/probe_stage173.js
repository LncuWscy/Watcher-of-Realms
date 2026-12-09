// 阶段173：10101 到底是哪个消息 —— 从客户端分派表取权威答案
//
// 本轮争点：
//   dump.cs 里 CmdId_Net_Connect_CS = 10001，但客户端实测发出的 msgid 是 10101；
//   而 CmdId_Role_Init_CS 恰好也等于 10101。
//   341B 载荷的字段名（sChannel/sDeviceId/iOSType/sClientIp…）只匹配
//   Cmd_Net_Connect_CS —— 但它的 Pack 里 tag 是连续的 0..0x0B，
//   实测 tag 却是 0,1,4,6,10,11,12,13,16,26,32,33,34 —— 对不上。
//
//   => 唯一可靠的办法：让客户端自己说。
//      客户端把 SC 分派到 handler 时，一定有 (msgid -> handler) 的查表。
//      本探针在 **GameServer 家族的 msgid 分派点** 上同时记录：
//        · 进来的 msgid
//        · 命中的 handler 类型名（通过 handler 对象的 il2cpp class 名）
//
// 已知锚点：
//   0x11D93A0  Handler_Net_Connect_SC.HandleMessage      （若 10102 命中它 -> 10102 是 Net_Connect_SC）
//   0x11D9A50  Handler_Net_Exchange_SessionKey_SC.HandleMessage
//   0x11D8630  Handler_BigMap_GetInit_SC.HandleMessage
//   0x11DD3B0  Handler_SRPG_GetInit_SC.HandleMessage
//   0x66C5D0   Handler_Net_Idle_SC.HandleMessage（空实现，不挂）
//
// 本探针挂 4 个 HandleMessage（不同函数，互不覆写），谁命中就说明
// 服务端回的那个 msgid 被识别成了哪条消息。
//
// 同时保留强制同步读，保证链路活着。
(function () {
  function apply(exportsObj) {
    exportsObj.arm173 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L173 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L173.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var FIX = !(fixMode === false || fixMode === 'false' || fixMode === 0 || fixMode === '0');

      var ga = null;
      var c = { fix: 0 };
      var hits = {};      // handler 名 -> 次数

      var HOOKS = [
        [0x11D93A0, 'Net_Connect_SC'],
        [0x11D9A50, 'Net_Exchange_SessionKey_SC'],
        [0x11D8630, 'BigMap_GetInit_SC'],
        [0x11DD3B0, 'SRPG_GetInit_SC'],
      ];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 强制同步读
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

        // 四个 handler，各自记录
        for (var i = 0; i < HOOKS.length; i++) {
          (function (rva, name) {
            try {
              Interceptor.attach(A(rva), {
                onEnter: function () {
                  hits[name] = (hits[name] || 0) + 1;
                  if (hits[name] <= 6) {
                    // ReturnMsg* 在 rdx（HandleMessage(ReturnMsg, ref Body)）
                    var mid = -1, rsp = -1;
                    try {
                      var p = this.context.rdx;
                      if (p && !p.isNull()) {
                        mid = p.add(0x1c).readS32();
                        rsp = p.add(0x20).readS32();
                      }
                    } catch (e) {}
                    L({ k: 'HIT', handler: name, n: hits[name],
                      msgid: mid, rsp: rsp, tid: tid() });
                  }
                }
              });
              L({ k: 'arm', n: name + '@0x' + rva.toString(16) });
            } catch (e) {
              L({ k: 'arm-fail', n: name, e: '' + e });
            }
          })(HOOKS[i][0], HOOKS[i][1]);
        }

        out.ok = true;
        out.note = 'armed173(handler 归属判定) ' + (FIX ? 'FIX-ON' : 'OBSERVE');
        out.log = globalThis.__L173;
        globalThis.__STAT173 = function () {
          var o = {};
          for (var k in hits) o[k] = hits[k];
          o.fix = c.fix;
          return o;
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L173;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain173 = function () {
      var a = globalThis.__L173 || [];
      globalThis.__L173 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT173 ? globalThis.__STAT173() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
