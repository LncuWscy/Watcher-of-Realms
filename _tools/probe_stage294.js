// 阶段294：在游戏内执行 Lua，直接问清楚 _RoleInit 卡在哪
//
// 【为什么要这么做】
//   已经连续排掉：
//     probe274  C# 收到 10102                    ✅
//     probe283  Lua 桥 Invoke(10102, code=0)     ✅
//     probe292  10102 之后没有 RoleInit 广播      ← 闸门在 Broadcast 之前
//   间接观测已经到极限，必须在 Lua 里直接查状态。
//
// 【入口】
//   xLua 的 LuaEnv.DoString(string chunk, string chunkName, LuaTable env)
//     RVA 0x1D70F20
//   返回 object[]（多返回值）
//
// 【难点】
//   需要一个 LuaEnv 实例。LuaEnv 是 xLua 的核心，游戏里通常有全局单例。
//   本探针从 LuaEventCenterImpl 的 env 字段（+0x10）拿：
//     先 hook PreBroadcast 抓到 this（LuaEventCenterImpl*），
//     再从 [this+0x10] 读出 env。
//   拿到 env 后调 DoString。
//
// 用法：
//   1. arm294()             —— 挂 PreBroadcast 抓 env
//   2. run294(luaCode)      —— 在游戏内执行 Lua（延迟到 env 就绪）
(function () {
  function apply(exportsObj) {
    var envPtr = null;
    var ecPtr = null;

    exportsObj.arm294 = function () {
      var out = { ok: false, note: '', log: [] };
      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0xFE3080), {
          onEnter: function () {
            if (!ecPtr) {
              ecPtr = this.context.rcx;
              try {
                envPtr = ecPtr.add(0x10).readPointer();
              } catch (e) { envPtr = null; }
            }
          }
        });

        out.ok = true;
        out.note = 'armed294(等 PreBroadcast 抓 LuaEnv)';
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        return JSON.stringify(out);
      }
    };

    exportsObj.stat294 = function () {
      return JSON.stringify({
        ec: ecPtr ? ecPtr.toString() : null,
        env: envPtr ? envPtr.toString() : null
      });
    };

    exportsObj.run294 = function (luaCode) {
      var res = { ok: false, note: '', out: [] };
      if (!envPtr || envPtr.isNull()) {
        res.note = 'LuaEnv 未就绪（先 arm294 并等 PreBroadcast 触发）';
        return JSON.stringify(res);
      }
      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        // object[] DoString(string chunk, string chunkName, LuaTable env)
        //   rcx=this(env), rdx=chunk*, r8=chunkName*, r9=env(LuaTable, 可为 null)
        var f = new NativeFunction(ga.base.add(0x1D70F20), 'pointer',
                                   ['pointer', 'pointer', 'pointer', 'pointer']);
        var chunk = Memory.allocUtf16String(luaCode);
        var name = Memory.allocUtf16String('@rea_probe');
        var arr = f(envPtr, chunk, name, ptr(0));
        res.ok = true;
        res.arr = arr.toString();
        // object[] 布局：+0x18 = length, +0x20 = 元素起始（il2cpp 数组）
        try {
          var len = arr.add(0x18).readS32();
          res.len = len;
          for (var i = 0; i < Math.min(len, 8); i++) {
            var el = arr.add(0x20 + i * 8).readPointer();
            res.out.push(el.toString());
          }
        } catch (e) { res.err = '' + e; }
      } catch (e) {
        res.note = 'EXC ' + e;
      }
      return JSON.stringify(res);
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
