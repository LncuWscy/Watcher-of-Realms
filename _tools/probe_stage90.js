// 阶段90：主动初始化 GameServerConfig —— 突破 m_loginReceiveMessage=null 关卡
//
// 根因链（阶段52/53 铁证）：
//   GameServerConfig.Init() 从未被调用（probe88/89 init=0）
//   → m_loginReceiveMessage（+0xF0）保持 NULL
//   → HandleMessage(CheckUpgrade_SC) 在 0xFD225D test rsi,rsi 静默退出
//   → InitGameServer 永远不执行
//
// 本探针用 il2cpp 反射：
//   1. 拿 GameServerConfig 类 + _instance 静态字段（Singleton<T> 基类）
//   2. 读当前单例实例 + 它的 +0xF0 字段
//   3. 若 +0xF0 为 null，用 il2cpp_runtime_invoke 调 Init()
//   4. 验证 Init 后 +0xF0 是否非空
//
// 注意：GameServerConfig 继承 Singleton<GameServerConfig>，
//   _instance 静态字段在基类。IL2CPP 通常把基类静态字段并入派生类字段列表。
(function () {
  function apply(exportsObj) {
    exportsObj.arm90 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L90 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L90.push(o); return o; };

      try {
        var g = function (n) { return Module.getGlobalExportByName(n); };
        var dom = new NativeFunction(g('il2cpp_domain_get'), 'pointer', [])();
        new NativeFunction(g('il2cpp_thread_attach'), 'pointer', ['pointer'])(dom);
        var ns = function (s) { return Memory.allocUtf8String(s); };
        var ao = new NativeFunction(g('il2cpp_domain_assembly_open'), 'pointer', ['pointer', 'pointer']);
        var ai = new NativeFunction(g('il2cpp_assembly_get_image'), 'pointer', ['pointer']);
        var img = ai(ao(dom, ns('Assembly-CSharp.dll')));
        var cfn = new NativeFunction(g('il2cpp_class_from_name'), 'pointer', ['pointer', 'pointer', 'pointer']);

        // GameServerConfig 类（无命名空间，dump.cs 确认）
        var GSC = cfn(img, ns(''), ns('GameServerConfig'));
        if (GSC.isNull()) {
          out.note = 'GameServerConfig class not found';
          return JSON.stringify(out);
        }
        L({ k: 'class', cls: 'GameServerConfig', ptr: GSC.toString() });

        // 静态字段 _instance（Singleton<T> 基类）
        var getField = new NativeFunction(g('il2cpp_class_get_field_from_name'), 'pointer', ['pointer', 'pointer']);
        var staticGet = new NativeFunction(g('il2cpp_field_static_get_value'), 'void', ['pointer', 'pointer']);

        var flInstance = getField(GSC, ns('_instance'));
        if (flInstance.isNull()) {
          // 基类字段可能不在派生类字段列表，尝试直接找
          flInstance = getField(GSC, ns('instance'));
        }
        L({ k: 'field', name: '_instance', found: !flInstance.isNull() });

        var instPtr = ptr(0);
        if (!flInstance.isNull()) {
          var outBuf = Memory.alloc(Process.pointerSize);
          try {
            staticGet(flInstance, outBuf);
            instPtr = outBuf.readPointer();
          } catch (e) { L({ k: 'staticGet-err', e: '' + e }); }
        }
        L({ k: 'instance', ptr: instPtr.isNull() ? 'NULL' : instPtr.toString() });

        // 读 +0xF0（m_loginReceiveMessage）
        var f0 = 'NULL';
        if (!instPtr.isNull()) {
          var p = instPtr.add(0xf0).readPointer();
          f0 = p.isNull() ? 'NULL' : p.toString();
        }
        L({ k: 'm_loginReceiveMessage', value: f0 });

        // 若 null，尝试调 Init()
        var getMethod = new NativeFunction(g('il2cpp_class_get_method_from_name'), 'pointer', ['pointer', 'pointer', 'int']);
        var invoke = new NativeFunction(g('il2cpp_runtime_invoke'), 'pointer', ['pointer', 'pointer', 'pointer', 'pointer']);

        var initM = getMethod(GSC, ns('Init'), 0);
        L({ k: 'method', name: 'Init', found: !initM.isNull() });

        var initInvoked = false;
        if (!initM.isNull() && !instPtr.isNull()) {
          try {
            var exc = Memory.alloc(8);
            invoke(initM, instPtr, ptr(0), exc);
            var excVal = exc.readPointer();
            initInvoked = true;
            L({ k: 'Init-invoked', exc: excVal.isNull() ? 'NULL' : excVal.toString() });
          } catch (e) { L({ k: 'Init-err', e: '' + e }); }
        }

        // 再次读 +0xF0 验证
        if (!instPtr.isNull()) {
          var p2 = instPtr.add(0xf0).readPointer();
          L({ k: 'm_loginReceiveMessage.after', value: p2.isNull() ? 'NULL' : p2.toString() });
        }

        out.ok = true;
        out.note = 'armed90 initInvoked=' + initInvoked;
        out.log = globalThis.__L90;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L90;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain90 = function () {
      var a = globalThis.__L90 || [];
      globalThis.__L90 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
