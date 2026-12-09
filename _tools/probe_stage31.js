// 阶段31：枚举运行期 Lua 侧注册过的全部 msgid —— 直接验证「8 有没有处理函数」
//
// 依据（阶段17，已确证）：
//   0x205BEE0 LuaNetworkManager.OnLuaNetworkEventCallback
//     205BF7A  mov rdi,[rax]        ; luaMessageCallback
//     205BF80  je 0x205BFE1         ; 空 → 直接返回
//     205BFDC  call 0x205D6E0       ; LuaMessageCallback.Invoke(msgid, scBytes, rspCode, csBytes)
//   → 消息走 Lua，不走 C# 的 DisPatch / MessageHandler
//
//   0x205C000 LuaNetworkManager.RegisterLua(int messageId)
//   → 凡是注册过的 msgid 都会经过这里
//   0x205C1C0 LuaNetworkManager.SendMessage(...)
//   → 客户端发出的请求也经过这里
//
// 本探针回答三个问题：
//   Q1 运行期注册了哪些 msgid？8 在不在？
//   Q2 8 号响应是否真的被送进 LuaMessageCallback.Invoke？
//   Q3 送进去时 scBytes / rspCode / csBytes 是什么？
//
// 只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm31 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L31 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L31.push(o); return o; };

      // 去重集合：已注册 msgid
      var registered = {};
      globalThis.__REG31 = registered;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ---- Q1: RegisterLua(ecx = messageId) ----
        Interceptor.attach(A(0x205C000), {
          onEnter: function () {
            try {
              var id = this.context.ecx.toInt32();
              if (!registered[id]) {
                registered[id] = 1;
                L({ k: 'REG', msgid: id });
              }
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'RegisterLua', rva: '0x205C000' });

        // ---- Q2/Q3: LuaMessageCallback.Invoke(msgid, scBytes, rspCode, csBytes) ----
        // 签名: rcx=this, edx=messageId, r8=scBytes(SdpString obj), r9d=rspCode,
        //       [rsp+0x20]=csBytes
        Interceptor.attach(A(0x205D6E0), {
          onEnter: function (args) {
            var rec = { k: 'LUA-INVOKE' };
            try {
              rec.msgid = args[1].toInt32();
              rec.rspCode = args[2].toInt32();
              try {
                var sc = args[3];
                if (!sc.isNull()) {
                  rec.scPtr = sc.toString();
                  // SdpString: +0x00 value? +0x08 bytes? 读长度字段做探测
                  try { rec.scLen = sc.add(0x18).readS32(); } catch (e) { rec.scLenErr = 1; }
                } else { rec.scNull = true; }
              } catch (e) { rec.scErr = '' + e; }
              try {
                var cs = this.context.rsp.add(0x20).readPointer();
                rec.csNull = cs.isNull();
              } catch (e) {}
              rec.registered = !!registered[rec.msgid];
            } catch (e) { rec.err = '' + e; }
            L(rec);
          }
        });
        L({ k: 'arm', n: 'LuaMessageCallback.Invoke', rva: '0x205D6E0' });

        // ---- 对照：客户端发出请求（SendMessage）----
        Interceptor.attach(A(0x205C1C0), {
          onEnter: function () {
            try {
              L({ k: 'SEND', msgid: this.context.ecx.toInt32() });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'SendMessage', rva: '0x205C1C0' });

        out.ok = true;
        out.note = 'armed31';
        out.log = globalThis.__L31;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L31;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain31 = function () {
      var a = globalThis.__L31 || [];
      globalThis.__L31 = [];
      var keys = [];
      var r = globalThis.__REG31 || {};
      for (var k in r) keys.push(parseInt(k, 10));
      keys.sort(function (x, y) { return x - y; });
      return JSON.stringify({ log: a, registeredIds: keys,
                              has8: !!r[8] });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
