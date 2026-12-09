// 阶段55：用 il2cpp_runtime_invoke 正确调用 LoginCheckUpgradeCS(NULL)，绕开公告
//
// 阶段54 失败原因：NativeFunction 裸调 LoginCheckUpgradeCS 缺少 IL2CPP 托管上下文，
//   报 access violation 0x10。
//
// 正确方式（参考 hook_authcs.js）：il2cpp_thread_attach + il2cpp_runtime_invoke。
//
// Net.LoginUtility.LoginCheckUpgradeCS(Action<bool>*) 是静态方法。
// 签名 void (Action<bool>)，参数是单个对象引用，传 NULL 走同步路径。
(function () {
  function apply(exportsObj) {
    exportsObj.arm55 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L55 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L55.push(o); return o; };

      try {
        var g = function (n) { return Module.getGlobalExportByName(n); };
        var dom = new NativeFunction(g('il2cpp_domain_get'), 'pointer', [])();
        new NativeFunction(g('il2cpp_thread_attach'), 'pointer', ['pointer'])(dom);
        var ns = function (s) { return Memory.allocUtf8String(s); };
        var ao = new NativeFunction(g('il2cpp_domain_assembly_open'), 'pointer', ['pointer', 'pointer']);
        var ai = new NativeFunction(g('il2cpp_assembly_get_image'), 'pointer', ['pointer']);
        var img = ai(ao(dom, ns('Assembly-CSharp.dll')));
        var cfn = new NativeFunction(g('il2cpp_class_from_name'), 'pointer', ['pointer', 'pointer', 'pointer']);
        var gm = new NativeFunction(g('il2cpp_class_get_methods'), 'pointer', ['pointer', 'pointer']);
        var invoke = new NativeFunction(g('il2cpp_runtime_invoke'), 'pointer',
          ['pointer', 'pointer', 'pointer', 'pointer']);

        function fm(k, n) {
          var it = Memory.alloc(8); it.writePointer(ptr(0));
          var c = 0;
          while (c++ < 9000) {
            var m = gm(k, it);
            if (m.isNull()) break;
            var p = m.add(0x10).readPointer();
            if (!p.isNull() && p.readUtf8String() === n) return m;
          }
          return ptr(0);
        }

        // LoginUtility 类 + LoginCheckUpgradeCS 方法
        var LU = cfn(img, ns('Net'), ns('LoginUtility'));
        if (LU.isNull()) {
          out.note = 'LoginUtility class not found';
          return JSON.stringify(out);
        }
        var cuMethod = fm(LU, 'LoginCheckUpgradeCS');
        if (cuMethod.isNull()) {
          out.note = 'LoginCheckUpgradeCS method not found';
          return JSON.stringify(out);
        }
        L({ k: 'method', cls: 'Net.LoginUtility', method: 'LoginCheckUpgradeCS',
            fnPtr: cuMethod.readPointer().toString() });

        // 1.6.46 flow observation. These hooks do not modify arguments or
        // return values; they show whether cmd 6 reaches the new handler.
        var ga = Process.getModuleByName('GameAssembly.dll');
        function observe(rva, name) {
          Interceptor.attach(ga.base.add(rva), {
            onEnter: function () {
              this.started = Date.now();
              L({ k: name + ':enter' });
            },
            onLeave: function () {
              L({ k: name + ':leave', elapsed: Date.now() - this.started });
            }
          });
        }
        observe(0xED92C0, 'CheckUpgrade.HandleMessage');
        observe(0xED8900, 'CheckUpgrade.InitGameServer');

        var fired = 0;
        globalThis.__fireNow55 = function () {
          try {
            // 静态方法：obj=NULL, args=[NULL]（单个 Action<bool>* 参数）
            var argsArr = Memory.alloc(8);
            argsArr.writePointer(ptr(0));   // NULL 回调 → 同步路径
            var exc = Memory.alloc(8);
            invoke(cuMethod, ptr(0), argsArr, exc);
            fired++;
            var excVal = exc.readPointer();
            L({ k: 'fireNow55', ok: 1, fired: fired,
                exc: excVal.isNull() ? null : excVal.toString() });
            return JSON.stringify({ ok: true, fired: fired,
                exc: excVal.isNull() ? null : excVal.toString() });
          } catch (e) {
            L({ k: 'fireNow55', ok: 0, e: '' + e });
            return JSON.stringify({ ok: false, e: '' + e });
          }
        };

        out.ok = true;
        out.note = 'armed55';
        out.log = globalThis.__L55;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L55;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain55 = function () {
      var a = globalThis.__L55 || [];
      globalThis.__L55 = [];
      return JSON.stringify({ log: a });
    };

    exportsObj.fireNow = function () {
      if (!globalThis.__fireNow55) return JSON.stringify({ ok: false, e: 'not armed' });
      return globalThis.__fireNow55();
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
