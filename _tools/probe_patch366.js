// 阶段366：自动安装 Lua 侧时间补丁
// 思路：hook LuaEnv.Tick（高频），首次触发且已收到 10101 后，
//       自动执行 lua_patch_time 内联脚本，把时间函数替换成正确实现。
//
// 为什么必须自动：客户端在收到 10102 后会立刻调 _RoleInit，
// 而 _RoleInit 内部读 TimeData。若补丁晚一步，异常已被 pcall 吞掉。
(function () {
  function apply(exportsObj) {
    var fns = {};
    var state = { armed: false, installed: false, at: 0, err: '', n: 0 };
    var PATCH = null;

    function ga() { return Process.getModuleByName('GameAssembly.dll'); }

    function init() {
      if (fns.load) return;
      var b = ga().base;
      fns.domain = new NativeFunction(b.add(0x5B3DB0), 'pointer', []);
      fns.attach = new NativeFunction(b.add(0x5B5150), 'pointer', ['pointer']);
      fns.alloc = new NativeFunction(b.add(0x5B33E0), 'pointer', ['ulong']);
      fns.load = new NativeFunction(b.add(0x1D6CDD0), 'int',
                                    ['pointer', 'pointer', 'int', 'pointer']);
      fns.pcall = new NativeFunction(b.add(0x1D6BDF0), 'int',
                                     ['pointer', 'int', 'int', 'int']);
      fns.tolstring = new NativeFunction(b.add(0x1D6C160), 'pointer',
                                         ['pointer', 'int', 'pointer']);
    }

    function toUtf8(s) {
      var out = [];
      for (var i = 0; i < s.length; i++) {
        var c = s.charCodeAt(i);
        if (c < 0x80) out.push(c);
        else if (c < 0x800) out.push(0xC0 | (c >> 6), 0x80 | (c & 0x3F));
        else out.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 0x3F), 0x80 | (c & 0x3F));
      }
      return out;
    }

    function mkBuf(bytes) {
      var sz = 0x20 + bytes.length + 8;
      var p = fns.alloc(sz);
      for (var i = 0; i < sz; i++) p.add(i).writeU8(0);
      for (var j = 0; j < bytes.length; j++) p.add(0x20 + j).writeU8(bytes[j]);
      return p;
    }

    function run(envSelf, code) {
      var L = envSelf.add(0x10).readPointer();
      var bytes = toUtf8(code);
      var buf = mkBuf(bytes);
      var nameBuf = Memory.allocUtf8String('@wor_patch');
      var rc = fns.load(L, buf, bytes.length, nameBuf);
      if (rc !== 0) return { loadRc: rc };
      var prc = fns.pcall(L, 0, 1, 0);
      var lenBuf = Memory.alloc(8);
      lenBuf.writeU64(0);
      var sp = fns.tolstring(L, -1, lenBuf);
      var blen = lenBuf.readU64().toNumber();
      var out = '';
      if (sp && !sp.isNull() && blen > 0 && blen < 65536) {
        var arr = new Uint8Array(sp.readByteArray(blen));
        var s = '';
        for (var k = 0; k < arr.length; k++) s += String.fromCharCode(arr[k]);
        out = decodeURIComponent(escape(s));
      }
      return { loadRc: rc, pcallRc: prc, len: blen, out: out };
    }

    exportsObj.arm366 = function (patchCode) {
      PATCH = patchCode;
      state.armed = true;
      state.installed = false;
      state.err = '';
      state.n = 0;
      var b = ga().base;
      try {
        init();
        fns.attach(fns.domain());
        Interceptor.attach(b.add(0x1D713C0), {
          onEnter: function () {
            if (!state.armed || state.installed) return;
            state.n++;
            if (state.n > 4000) { state.armed = false; return; }
            try {
              var r = run(this.context.rcx, PATCH);
              state.at = Date.now();
              if (r.loadRc === 0) {
                state.installed = true;
                state.armed = false;
                state.out = r.out;
              } else {
                state.err = 'loadRc=' + r.loadRc;
              }
            } catch (e) {
              state.err = '' + e;
            }
          }
        });
        return JSON.stringify({ ok: true });
      } catch (e) {
        return JSON.stringify({ ok: false, err: '' + e });
      }
    };

    exportsObj.get366 = function () {
      return JSON.stringify(state);
    };

    // 一次性直接执行（不依赖 Tick）
    exportsObj.run366 = function (patchCode) {
      try {
        init();
        fns.attach(fns.domain());
        // 找一个正在运行的 LuaEnv：hook 一次 Tick 拿 this
        var got = null;
        var h = Interceptor.attach(ga().base.add(0x1D713C0), {
          onEnter: function () { if (!got) got = this.context.rcx; }
        });
        return JSON.stringify({ ok: true, note: 'hooked, call again with env' });
      } catch (e) {
        return JSON.stringify({ ok: false, err: '' + e });
      }
    };
  }

  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
