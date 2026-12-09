// 阶段312：用 DoInvoke + PreBroadcast 双驱动执行 Lua（Tick 不可靠）
//
// 【probe310 的现象】
//   有时 fired=1 正常，有时 result={} —— LuaEnv.Tick 在 attach 之后
//   可能长时间不触发（游戏卡在登录页时帧循环很稀疏）。
//
// 【本探针】
//   同时 hook 三个高频入口，任一触发就执行。1.6.39 与 1.6.46
//   的 IL2CPP RVA 不同，按 GameAssembly 大小选择对应的真值组。
//   用 PreBroadcast 的 this 反推 env（[this+0x10]），三者都能拿到可用句柄。
(function () {
  function apply(exportsObj) {
    var fns = {};
    var pending = null;      // 兼容旧接口：单段一次性投入
    var queue = [];          // 分段投喂队列（大补丁走这里，避免长卡顿）
    var queueIndex = 0;
    var queueResult = null;
    var result = null;
    var attempts = 0;
    var lastEnv = null;

    function ga() { return Process.getModuleByName('GameAssembly.dll'); }

    function layout() {
      // Frida reports PE SizeOfImage, not the DLL's on-disk length.
      var imageSize = ga().size;
      if (imageSize === 99524608) {
        return {
          version: '1.6.46.841.1',
          load: 0x353F230, pcall: 0x353E250,
          gettop: 0x353D900, tolstring: 0x353E5C0,
          tick: 0x24BF020, doInvoke: 0xEEA540, preBroadcast: 0xEEA690
        };
      }
      if (imageSize !== 97517568) {
        throw new Error('Unsupported GameAssembly SizeOfImage: ' + imageSize);
      }
      return {
        version: '1.6.39.829.1',
        load: 0x1D6CDD0, pcall: 0x1D6BDF0,
        gettop: 0x1D6B4A0, settop: 0x1D6AED0, tolstring: 0x1D6C160,
        tick: 0x1D713C0, doInvoke: 0xFE2F30, preBroadcast: 0xFE3080
      };
    }

    function exported(name, fallback) {
      try { return ga().getExportByName(name); }
      catch (e) { return ga().base.add(fallback); }
    }

    function init() {
      if (fns.load) return;
      var b = ga().base;
      var o = layout();
      fns.layout = o;
      fns.alloc = new NativeFunction(exported('il2cpp_alloc', 0x5B33E0), 'pointer', ['ulong']);
      fns.load = new NativeFunction(b.add(o.load), 'int',
                                    ['pointer', 'pointer', 'int', 'pointer']);
      fns.pcall = new NativeFunction(b.add(o.pcall), 'int',
                                     ['pointer', 'int', 'int', 'int']);
      fns.gettop = new NativeFunction(b.add(o.gettop), 'int', ['pointer']);
      if (o.settop) fns.settop = new NativeFunction(b.add(o.settop), 'void', ['pointer', 'int']);
      fns.tolstring = new NativeFunction(b.add(o.tolstring), 'pointer',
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
      // Preserve the zeroed header/tail without per-byte native calls on Unity's thread.
      var block = new Uint8Array(sz);
      block.set(bytes, 0x20);
      p.writeByteArray(block.buffer);
      return p;
    }

    // 分段投喂：每次只执行 queue[queueIndex] 一段，返回值丢弃。
    var chunkTimes = [];
    function runChunk(envSelf) {
      var _t0 = Date.now();
      var L = envSelf.add(0x10).readPointer();
      var code = queue[queueIndex];
      var bytes = toUtf8(code);
      var buf = mkBuf(bytes);
      var rc = fns.load(L, buf, bytes.length, Memory.allocUtf8String('@wor_chunk'));
      var _t1 = Date.now();
      if (rc !== 0) {
        var lb = Memory.alloc(8); lb.writeU64(0);
        var sp = fns.tolstring(L, -1, lb);
        var n = lb.readU64().toNumber();
        var msg = '';
        if (sp && !sp.isNull() && n > 0 && n < 65536) {
          msg = Array.from(new Uint8Array(sp.readByteArray(n)))
            .map(function (x) { return String.fromCharCode(x); }).join('');
        }
        queueResult = { chunk: queueIndex, loadRc: rc, error: msg };
        queue = []; queueIndex = 0;
        return;
      }
      // pcall 必须检查返回值：某段执行抛错时若不清理，错误对象会留在栈上
      // 污染后续 load()，最终崩掉游戏主线程（客户表现：注入阶段进程退出、
      // 服务端收到 ConnectionResetError(10054)、frida 报 script has been destroyed）。
      var prc = fns.pcall(L, 0, 0, 0);
      var _t2 = Date.now();
      if (prc !== 0) {
        var lb2 = Memory.alloc(8); lb2.writeU64(0);
        var sp2 = fns.tolstring(L, -1, lb2);
        var n2 = lb2.readU64().toNumber();
        var msg2 = '';
        if (sp2 && !sp2.isNull() && n2 > 0 && n2 < 65536) {
          msg2 = Array.from(new Uint8Array(sp2.readByteArray(n2)))
            .map(function (x) { return String.fromCharCode(x); }).join('');
        }
        try { fns.settop(L, 0); } catch (e0) { }   // 清栈，别污染后续段
        queueResult = { chunk: queueIndex, pcallRc: prc, error: msg2 };
        queue = []; queueIndex = 0;
        return;
      }
      chunkTimes.push({ i: queueIndex, bytes: bytes.length,
                        loadMs: _t1 - _t0, execMs: _t2 - _t1 });
      queueIndex += 1;
      if (queueIndex >= queue.length) {
        queueResult = { ok: true, chunks: queue.length, pcallRc: 0 };
      }
    }

    function attempt(envSelf, tag) {
      var o = { tag: tag, attempt: ++attempts, self: envSelf.toString() };
      var started = Date.now();
      o.timingMs = {};
      try {
        var L = envSelf.add(0x10).readPointer();
        o.rawL = L.toString();
        var top = fns.gettop(L);
        o.stackRestored = false;
        lastEnv = envSelf;
        var bytes = toUtf8(pending);
        var encoded = Date.now();
        o.sourceBytes = bytes.length;
        o.timingMs.encode = encoded - started;
        var buf = mkBuf(bytes);
        var buffered = Date.now();
        o.timingMs.buffer = buffered - encoded;
        var nameBuf = Memory.allocUtf8String('@rea_probe');
        var rc = fns.load(L, buf, bytes.length, nameBuf);
        var loaded = Date.now();
        o.timingMs.load = loaded - buffered;
        o.loadRc = rc;
        if (rc === 0) {
          var prc = fns.pcall(L, 0, 1, 0);
          o.timingMs.execute = Date.now() - loaded;
          o.pcallRc = prc;
          var lenBuf = Memory.alloc(8);
          lenBuf.writeU64(0);
          var sp = fns.tolstring(L, -1, lenBuf);
          var blen = lenBuf.readU64().toNumber();
          o.len = blen;
          if (sp && !sp.isNull() && blen > 0 && blen < 4000000) {
            o.hex = Array.from(new Uint8Array(sp.readByteArray(blen)))
              .map(function (x) { return ('0' + x.toString(16)).slice(-2); })
              .join('');
          }
        } else {
          var loadLenBuf = Memory.alloc(8);
          loadLenBuf.writeU64(0);
          var loadSp = fns.tolstring(L, -1, loadLenBuf);
          var loadLen = loadLenBuf.readU64().toNumber();
          o.errorLen = loadLen;
          if (loadSp && !loadSp.isNull() && loadLen > 0 && loadLen < 4000000) {
            o.errorHex = Array.from(new Uint8Array(loadSp.readByteArray(loadLen)))
              .map(function (x) { return ('0' + x.toString(16)).slice(-2); })
              .join('');
          }
        }
        if (fns.settop) {
          fns.settop(L, top);
          o.stackRestored = fns.gettop(L) === top;
        }
      } catch (e) {
        o.execErr = '' + e;
      }
      o.timingMs.total = Date.now() - started;
      result = o;
    }

    exportsObj.attach312 = function () {
      var r = { ok: false };
      try {
        init();
        // Lua runs only inside the game's existing native callbacks below.
        // Registering Frida's RPC thread here makes IL2CPP wait for that
        // long-lived thread during shutdown while the launcher waits for exit.
        r.thread = 'game-callback';
        r.ok = true;
        r.version = fns.layout.version;
      } catch (e) { r.err = '' + e; }
      return JSON.stringify(r);
    };

    exportsObj.set312 = function (code) {
      pending = code; result = null; attempts = 0;
      return JSON.stringify({ ok: true, len: code.length });
    };

    exportsObj.arm312 = function () {
      var out = { ok: false, note: '', hooks: [] };
      var b = ga().base;
      var o = layout();
      var shouldRun = function () {
        if (queue.length && queueIndex < queue.length) return true;
        return pending && attempts < 3 && (!result || result.loadRc !== 0);
      };
      try {
        // ① LuaEnv.Tick
        Interceptor.attach(b.add(o.tick), {
          onEnter: function () {
            if (queue.length && queueIndex < queue.length) {
              try { runChunk(this.context.rcx); } catch (e) { }
              return;
            }
            if (shouldRun()) attempt(this.context.rcx, 'Tick');
          }
        });
        out.hooks.push('Tick');
        // ② LuaEventCenterImpl.DoInvoke（rcx = ec）
        Interceptor.attach(b.add(o.doInvoke), {
          onEnter: function () {
            if (queue.length && queueIndex < queue.length) {
              try {
                var qe = this.context.rcx.add(0x10).readPointer();
                if (qe && !qe.isNull()) runChunk(qe);
              } catch (x) { }
              return;
            }
            if (!shouldRun()) return;
            try {
              var e = this.context.rcx.add(0x10).readPointer();
              if (e && !e.isNull()) attempt(e, 'DoInvoke');
            } catch (x) { }
          }
        });
        out.hooks.push('DoInvoke');
        // ③ PreBroadcast
        Interceptor.attach(b.add(o.preBroadcast), {
          onEnter: function () {
            if (queue.length && queueIndex < queue.length) {
              try {
                var qe2 = this.context.rcx.add(0x10).readPointer();
                if (qe2 && !qe2.isNull()) runChunk(qe2);
              } catch (x) { }
              return;
            }
            if (!shouldRun()) return;
            try {
              var e = this.context.rcx.add(0x10).readPointer();
              if (e && !e.isNull()) attempt(e, 'PreBroadcast');
            } catch (x) { }
          }
        });
        out.hooks.push('PreBroadcast');
        out.ok = true;
        out.note = 'armed312(三驱动,' + o.version + ')';
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        return JSON.stringify(out);
      }
    };

    exportsObj.set312Queue = function (chunks) {
      // 追加语义：已有积压就接在后面；空队列则从 0 开始
      chunks = chunks || [];
      if (queueIndex >= queue.length) {
        queue = chunks.slice();
        queueIndex = 0;
        queueResult = null;
      } else {
        queue = queue.concat(chunks);
      }
      return JSON.stringify({ ok: true, appended: chunks.length,
                              pending: queue.length - queueIndex,
                              total: queue.length });
    };

    exportsObj.get312Queue = function () {
      return JSON.stringify({ done: queue.length ? (queueIndex >= queue.length) : true,
                              index: queueIndex, total: queue.length,
                              times: chunkTimes, result: queueResult });
    };

    exportsObj.get312 = function () {
      return JSON.stringify({ attempts: attempts, result: result });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();

const global54Source="/* Version-locked adapters for v54 graphs on the installed v139 core. */\n#include <gum/guminterceptor.h>\ntypedef void *Ptr;\ntypedef unsigned char U8;\ntypedef unsigned short U16;\ntypedef unsigned int U32;\ntypedef int I32;\ntypedef long long I64;\nextern U8 state[];\n\nstatic Ptr ptr(Ptr p, int offset) { return *(Ptr *)((U8 *)p + offset); }\nstatic I32 i32(Ptr p, int offset) { return *(I32 *)((U8 *)p + offset); }\nstatic I64 i64(Ptr p, int offset) { return *(I64 *)((U8 *)p + offset); }\n\nstatic int text_is(Ptr text, const char *ascii) {\n    int n = 0, i;\n    if (!text) return 0;\n    while (ascii[n]) n++;\n    if (i32(text, 0x10) != n) return 0;\n    for (i = 0; i < n; i++)\n        if (*(U16 *)((U8 *)text + 0x14 + i * 2) != (U8)ascii[i]) return 0;\n    return 1;\n}\n\nstatic int scoped(Ptr node, int check) {\n    Ptr script, name;\n    int id;\n    if (check != 68 && check != 69) return 0;\n    if (!node || !(script = ptr(node, 0x28))) return 0;\n    name = ptr(script, 0x18);\n    id = i32(node, 0x10);\n    if (check == 68)\n        return (id == 127 && text_is(name, \"skill_234631\")) ||\n               (id == 6 && text_is(name, \"skill_234641\"));\n    if (check == 69)\n        return (id == 34 && text_is(name, \"skill_234601\")) ||\n               (id == 27 && text_is(name, \"skill_234603\"));\n    return 0;\n}\n\n/* The v139 Dictionary entries have signed hashCode, next, key, value. */\nstatic Ptr dict_entry(Ptr dictionary, I32 key, int stride) {\n    Ptr entries;\n    I32 count, i;\n    if (!dictionary || !(entries = ptr(dictionary, 0x18))) return 0;\n    count = i32(dictionary, 0x20);\n    if (count < 0 || count > 65536 || count > i32(entries, 0x18)) return 0;\n    for (i = 0; i < count; i++) {\n        Ptr entry = (U8 *)entries + 0x20 + i * stride;\n        if (i32(entry, 0) >= 0 && i32(entry, 8) == key) return entry;\n    }\n    return 0;\n}\n\nstatic Ptr component_node(Ptr entity, I32 type) {\n    Ptr node;\n    int limit = 4096;\n    if (!entity) return 0;\n    node = ptr(entity, 0x28);\n    while (node && limit-- > 0) {\n        if (i32(node, 0x10) == type) return node;\n        node = ptr(node, 0x28);\n    }\n    return 0;\n}\n\nstatic Ptr component(Ptr entity, I32 type) {\n    Ptr node = component_node(entity, type);\n    return node ? ptr(node, 0x18) : 0;\n}\n\nint evaluate(Ptr node) {\n    Ptr data, script, runtime, buff, entity, comp, own_runtime, entry, shield_entry;\n    I32 check, change;\n    I64 maximum, current = 0;\n    struct Shield { U32 uid; U32 padding; I64 value; } shield;\n    Ptr (*get_target)(Ptr, I32, Ptr);\n    Ptr (*get_buff)(Ptr, I32, Ptr);\n    Ptr (*get_subject)(Ptr, Ptr);\n    U8 (*find_shield)(Ptr, U32, Ptr, Ptr);\n    if (!node || !(data = ptr(node, 0x18))) return -1;\n    check = i32(data, 0x3c);\n    if (!scoped(node, check)) return -1;\n    script = ptr(node, 0x28);\n    runtime = ptr(script, 0x80);\n    if (!runtime) return 6;\n    if (check == 68) {\n        buff = ptr(runtime, 0x38);\n        if (!buff) return 6;\n        change = i32(buff, 0x78);\n        return change > 0 ? 0 : (change < 0 ? 1 : 6);\n    }\n    /* Only the constant parameters proven in these two source nodes are accepted. */\n    if (i32(data, 0x38) != 2 || i32(data, 0x40) != 234641 ||\n        i32(data, 0x44) != -1 || i32(data, 0x50) != -1 ||\n        !text_is(ptr(data, 0x48), \"1\")) {\n        (*(U32 *)(state + 56))++;\n        return 6;\n    }\n    get_target = (Ptr (*)(Ptr, I32, Ptr))ptr(state, 8);\n    get_buff = (Ptr (*)(Ptr, I32, Ptr))ptr(state, 16);\n    get_subject = (Ptr (*)(Ptr, Ptr))ptr(state, 24);\n    find_shield = (U8 (*)(Ptr, U32, Ptr, Ptr))ptr(state, 32);\n    entity = get_target(runtime, 2, 0);\n    if (!entity || component_node(entity, 2)) return 6;\n    comp = component(entity, 36);\n    if (!comp) return 6;\n    buff = get_buff(comp, 234641, 0);\n    if (!buff) return 3;\n    own_runtime = ptr(buff, 0x38);\n    if (!own_runtime || !(own_runtime = ptr(own_runtime, 0x80))) return 2;\n    entry = dict_entry(ptr(own_runtime, 0x58), 1, 24);\n    if (!entry || (maximum = i64(entry, 16)) <= 0) return 2;\n    shield_entry = dict_entry(ptr(own_runtime, 0x50), 1, 16);\n    if (shield_entry) {\n        Ptr owner = get_subject(own_runtime, 0);\n        shield.uid = 0;\n        shield.padding = 0;\n        shield.value = 0;\n        if (owner && find_shield(owner, (U32)i32(shield_entry, 12), &shield, 0))\n            current = shield.value;\n    }\n    return current >= maximum ? 0 : 1;\n}\n\nvoid shim(Ptr node, Ptr who, I32 out_index, Ptr method) {\n    int result = evaluate(node);\n    if (result < 0) {\n        void (*original)(Ptr, Ptr, I32, Ptr) = (void (*)(Ptr, Ptr, I32, Ptr))ptr(state, 0);\n        (*(U32 *)(state + 48))++;\n        if (original) original(node, who, out_index, method);\n    } else {\n        void (*send_out)(Ptr, Ptr, I32, Ptr) = (void (*)(Ptr, Ptr, I32, Ptr))ptr(state, 40);\n        (*(U32 *)(state + 52))++;\n        *(I32 *)(state + 60) = result;\n        send_out(node, node, result, 0);\n    }\n}\n\nint settle_one(Ptr node) {\n    Ptr script, data, runtime, entity, comp, buffs, items, buff, attributes, values;\n    Ptr (*get_target)(Ptr, I32, Ptr);\n    U8 (*settle)(Ptr, Ptr);\n    int count, i, j, n;\n    if (!node || !(script = ptr(node, 0x28)) || i32(node, 0x10) != 1 ||\n        !text_is(ptr(script, 0x18), \"skill_237105\")) return -1;\n    data = ptr(node, 0x18);\n    if (!data || i32(data, 0x38) != 1 || i32(data, 0x3c) != 2 ||\n        !text_is(ptr(data, 0x58), \"200039\")) {\n        (*(U32 *)(state + 56))++;\n        return 0;\n    }\n    runtime = ptr(script, 0x80);\n    get_target = (Ptr (*)(Ptr, I32, Ptr))ptr(state, 8);\n    entity = runtime ? get_target(runtime, 2, 0) : 0;\n    if (!entity || component_node(entity, 2)) return 0;\n    comp = component(entity, 36);\n    if (!comp || !(buffs = ptr(comp, 0x28)) || !(items = ptr(buffs, 0x10))) return 0;\n    count = i32(buffs, 0x18);\n    if (count < 0 || count > 65536 || count > i32(items, 0x18)) return 0;\n    for (i = 0; i < count; i++) {\n        buff = ptr(items, 0x20 + i * 8);\n        if (!buff || !(attributes = ptr(buff, 0x80)) || !(values = ptr(attributes, 0x10))) continue;\n        n = i32(attributes, 0x18);\n        if (n < 0 || n > 65536 || n > i32(values, 0x18)) continue;\n        for (j = 0; j < n; j++) {\n            if (i32(values, 0x20 + j * 4) == 200039) {\n                settle = (U8 (*)(Ptr, Ptr))ptr(state, 128);\n                settle(buff, 0);\n                return 0;\n            }\n        }\n    }\n    return 0;\n}\n\nvoid shim_settle(Ptr node, Ptr who, I32 out_index, Ptr method) {\n    int result = settle_one(node);\n    if (result < 0) {\n        void (*original)(Ptr, Ptr, I32, Ptr) = (void (*)(Ptr, Ptr, I32, Ptr))ptr(state, 120);\n        (*(U32 *)(state + 136))++;\n        if (original) original(node, who, out_index, method);\n    } else {\n        void (*send_out)(Ptr, Ptr, I32, Ptr) = (void (*)(Ptr, Ptr, I32, Ptr))ptr(state, 40);\n        (*(U32 *)(state + 140))++;\n        send_out(node, node, 0, 0);\n    }\n}\n\nPtr limit_target_attribute(Ptr node) {\n    Ptr script, runtime, target, attribute;\n    Ptr (*get_target)(Ptr, I32, Ptr);\n    int id;\n    if (!node || !(script = ptr(node, 0x28)) ||\n        !text_is(ptr(script, 0x18), \"skill_234641\")) return 0;\n    id = i32(node, 0x10);\n    if (id != 1 && id != 9) return 0;\n    runtime = ptr(script, 0x80);\n    if (!runtime) return 0;\n    get_target = (Ptr (*)(Ptr, I32, Ptr))ptr(state, 8);\n    target = get_target(runtime, 1, 0);\n    attribute = component(target, 5);\n    return attribute ? ptr(attribute, 0x28) : 0;\n}\n\nvoid on_formula_enter(GumInvocationContext *context) {\n    Ptr attribute;\n    if (gum_invocation_context_get_return_address(context) != ptr(state, 160)) return;\n    if ((I32)(gsize)gum_invocation_context_get_nth_argument(context, 0) != 109) return;\n    attribute = limit_target_attribute((Ptr)context->cpu_context->r15);\n    if (attribute) {\n        gum_invocation_context_replace_nth_argument(context, 2, attribute);\n        (*(U32 *)(state + 240))++;\n    }\n}\n\nint mark_subject_effect(Ptr node, Ptr data) {\n    Ptr script, runtime, bullet;\n    int id, scoped_node = 0;\n    U32 host;\n    if (!node || !data || !(script = ptr(node, 0x28))) return 0;\n    id = i32(node, 0x10);\n    if (text_is(ptr(script, 0x18), \"skill_29237103\")) scoped_node = id == 4 || id == 16;\n    if (text_is(ptr(script, 0x18), \"skill_29237104\")) scoped_node = id == 4 || id == 17;\n    if (text_is(ptr(script, 0x18), \"skill_29237105\")) scoped_node = id == 7 || id == 16;\n    if (!scoped_node || !text_is(ptr(data, 8), \"unit_lord05_skill1_beboom\")) return 0;\n    runtime = ptr(script, 0x80);\n    if (!runtime) return 0;\n    host = (U32)i32(runtime, 0x18);\n    bullet = ptr(runtime, 0x30);\n    if (bullet) host = (U32)i32(bullet, 0x10);\n    /* Both native struct versions are 0x50 bytes. Only old tail padding is used. */\n    *((U8 *)data + 0x4a) = 0x54;\n    *((U8 *)data + 0x4b) = 0xa5;\n    *(U32 *)((U8 *)data + 0x4c) = host;\n    return 1;\n}\n\nvoid on_effect_box_enter(GumInvocationContext *context) {\n    if (gum_invocation_context_get_return_address(context) != ptr(state, 168)) return;\n    if (mark_subject_effect((Ptr)context->cpu_context->rbx,\n            gum_invocation_context_get_nth_argument(context, 1)))\n        (*(U32 *)(state + 244))++;\n}\n\nint apply_subject_rotation(Ptr presenter, Ptr data) {\n    Ptr manager, effect, battle, world, view, transform, klass;\n    Ptr (*manager_instance)(Ptr);\n    Ptr (*effect_item)(Ptr, U32, Ptr);\n    Ptr (*view_world)(Ptr, Ptr);\n    Ptr (*entity_view)(Ptr, U32, Ptr);\n    Ptr (*get_transform)(Ptr, Ptr);\n    U8 (*not_null)(Ptr, Ptr, Ptr);\n    void (*set_rotation)(Ptr, Ptr, Ptr);\n    Ptr (*bind_rotation)(Ptr, Ptr, I32, Ptr);\n    float rotation[4];\n    U32 host, target;\n    if (!data || *((U8 *)data + 0x4a) != 0x54 || *((U8 *)data + 0x4b) != 0xa5) return -1;\n    host = (U32)i32(data, 0x4c);\n    target = (U32)i32(data, 4);\n    if (!host || host == target || !presenter) return 0;\n    manager_instance = (Ptr (*)(Ptr))ptr(state, 184);\n    effect_item = (Ptr (*)(Ptr, U32, Ptr))ptr(state, 192);\n    view_world = (Ptr (*)(Ptr, Ptr))ptr(state, 200);\n    entity_view = (Ptr (*)(Ptr, U32, Ptr))ptr(state, 208);\n    get_transform = (Ptr (*)(Ptr, Ptr))ptr(state, 216);\n    set_rotation = (void (*)(Ptr, Ptr, Ptr))ptr(state, 224);\n    not_null = (U8 (*)(Ptr, Ptr, Ptr))ptr(state, 232);\n    battle = ptr(presenter, 0x10);\n    if (!battle || !(world = view_world(battle, 0))) return 0;\n    view = entity_view(world, host, 0);\n    if (!view) return 0;\n    manager = manager_instance(0);\n    effect = manager ? effect_item(manager, (U32)i32(data, 0), 0) : 0;\n    if (!effect || !not_null(effect, 0, 0)) return 0;\n    transform = get_transform(effect, 0);\n    if (!transform) return 0;\n    klass = ptr(view, 0);\n    bind_rotation = (Ptr (*)(Ptr, Ptr, I32, Ptr))ptr(klass, 0x2d0);\n    bind_rotation(rotation, view, 6, ptr(klass, 0x2d8));\n    set_rotation(transform, rotation, 0);\n    return 1;\n}\n\ntypedef struct { Ptr presenter; Ptr data; } ViewInvocation;\nvoid on_effect_view_enter(GumInvocationContext *context) {\n    ViewInvocation *invocation;\n    Ptr note, list, items, boxed;\n    invocation = (ViewInvocation *)gum_invocation_context_get_listener_invocation_data(context, sizeof(ViewInvocation));\n    invocation->presenter = 0;\n    invocation->data = 0;\n    note = gum_invocation_context_get_nth_argument(context, 1);\n    if (!note || !(list = ptr(note, 0x18)) || i32(list, 0x18) < 1 ||\n        !(items = ptr(list, 0x10)) || !(boxed = ptr(items, 0x20))) return;\n    invocation->presenter = gum_invocation_context_get_nth_argument(context, 0);\n    invocation->data = (U8 *)boxed + 0x10;\n}\nvoid on_effect_view_leave(GumInvocationContext *context) {\n    ViewInvocation *invocation;\n    int result;\n    invocation = (ViewInvocation *)gum_invocation_context_get_listener_invocation_data(context, sizeof(ViewInvocation));\n    result = apply_subject_rotation(invocation->presenter, invocation->data);\n    if (result == 1) (*(U32 *)(state + 248))++;\n    else if (result == 0) (*(U32 *)(state + 252))++;\n}\n\n#ifdef WOR_GLOBAL54_TEST\nPtr test_target(Ptr runtime, I32 type, Ptr method) { return ptr(state, 64); }\nPtr test_buff(Ptr comp, I32 id, Ptr method) { return ptr(state, 72); }\nPtr test_subject(Ptr runtime, Ptr method) { return ptr(state, 80); }\nU8 test_find_shield(Ptr entity, U32 uid, Ptr output, Ptr method) {\n    if (!i32(state, 92) || uid != (U32)i32(state, 88)) return 0;\n    *(I64 *)((U8 *)output + 8) = i64(state, 96);\n    return 1;\n}\nvoid test_send(Ptr node, Ptr who, I32 output, Ptr method) { *(I32 *)(state + 104) = output; }\nvoid test_original(Ptr node, Ptr who, I32 output, Ptr method) { *(I32 *)(state + 104) = 1000 + output; }\nU8 test_settle(Ptr buff, Ptr method) {\n    (*(U32 *)(state + 144))++;\n    *(Ptr *)(state + 152) = buff;\n    return 1;\n}\nPtr test_manager(Ptr method) { return ptr(state, 264); }\nPtr test_effect(Ptr manager, U32 uid, Ptr method) { return uid == (U32)i32(state, 272) ? ptr(state, 280) : 0; }\nPtr test_world(Ptr battle, Ptr method) { return ptr(state, 288); }\nPtr test_view(Ptr world, U32 uid, Ptr method) { return uid == (U32)i32(state, 296) ? ptr(state, 304) : 0; }\nPtr test_transform(Ptr effect, Ptr method) { return ptr(state, 312); }\nU8 test_not_null(Ptr a, Ptr b, Ptr method) { return (U8)i32(state, 320); }\nvoid test_set_rotation(Ptr transform, Ptr rotation, Ptr method) {\n    int i;\n    for (i = 0; i < 16; i++) state[328 + i] = *((U8 *)rotation + i);\n    (*(U32 *)(state + 360))++;\n}\nPtr test_bind_rotation(Ptr output, Ptr view, I32 bind, Ptr method) {\n    int i;\n    for (i = 0; i < 16; i++) *((U8 *)output + i) = state[344 + i];\n    return output;\n}\nvoid test_effect_view(Ptr presenter, Ptr notification, Ptr method) {\n    (*(U32 *)(state + 364))++;\n}\nPtr test_formula(I32 formula, Ptr subject, Ptr attribute, Ptr method) {\n    (*(U32 *)(state + 368))++;\n    return attribute;\n}\nPtr test_box(Ptr klass, Ptr data) {\n    (*(U32 *)(state + 372))++;\n    return data;\n}\n#endif\n";
const global54Methods={"check": {"rva": 32293200, "bytes": "48894c24085541544155415641574881ecb0010000488d6c"}, "target": {"rva": 19322480, "bytes": "48895c2408574883ec408bfa488bd9803de4542a04007551"}, "buff": {"rva": 13120704, "bytes": "48895c24104889742418574883ec408bfa488bd933f64038"}, "subject": {"rva": 19319904, "bytes": "48895c24104889742418574883ec40488bd933f64038359b"}, "shield": {"rva": 8639920, "bytes": "48895c24084889742410574883ec600f29742450498bf88b"}, "send": {"rva": 19293680, "bytes": "48895c241048896c241856574154415641574883ec50458b"}, "settle_node": {"rva": 32317952, "bytes": "48894c24085541544155415641574881ec80000000488d6c"}, "settle_buff": {"rva": 13042832, "bytes": "40534883ec20488bd9488b49604885c974758b434485c074"}, "formula": {"rva": 23063200, "bytes": "48895c24205556415441554156488dac2490feffff4881ec"}, "box": {"rva": 6230176, "bytes": "48895c241048896c2418565741564883ec20488bf2488bf9"}, "effect_view": {"rva": 13373872, "bytes": "488bc44889580848897010488978184c8960205541564157"}, "formula_return": {"rva": 37603008, "bytes": "488bd8488b7d28e991000000488b1d35a14a03f6832f0100"}, "box_return": {"rva": 33311290, "bytes": "4885ff745a4533c94c8bc0ba12000000488bcfe84e47b4fe"}, "manager": {"rva": 14396336, "bytes": "4883ec48803de952750400754f488b0564457404486388b8"}, "effect_item": {"rva": 14408544, "bytes": "48895c240848897c241055488d6c24b04881ec500100008b"}, "view_world": {"rva": 12936752, "bytes": "40534883ec40488bd9803d5e8b8b04007550488b05df8a8a"}, "entity_view": {"rva": 14455248, "bytes": "48895c24104889742418574883ec408bfa488bd933f64038"}, "transform": {"rva": 52504368, "bytes": "40534883ec20488b05234d3102488bd94885c07518488d0d"}, "set_rotation": {"rva": 53141616, "bytes": "48895c2408574883ec20488b0577a82702488bda488bf948"}, "not_null": {"rva": 54222384, "bytes": "48895c24084889742410574883ec40488bfa488bd933f640"}};

(() => {
    const status={revision:1,installed:false,requiresCore:'1.6.39.829.1',error:null};
    globalThis.__WOR_GLOBAL54_COMBAT=status;
    if(typeof rpc.exports.arm312!=='function')throw Error('Global54 bridge needs the established arm312 entry');
    rpc.exports.global54status=function(){
        if(status.state){status.oldCalls=status.state.add(48).readU32();status.compatCalls=status.state.add(52).readU32();
            status.parameterErrors=status.state.add(56).readU32();status.lastOutput=status.state.add(60).readS32();}
        return {revision:status.revision,installed:status.installed,error:status.error,
            oldCalls:status.oldCalls||0,compatCalls:status.compatCalls||0,
            parameterErrors:status.parameterErrors||0,lastOutput:status.lastOutput,
            shieldTargetCorrections:status.state?status.state.add(240).readU32():0,
            markedSubjectEffects:status.state?status.state.add(244).readU32():0,
            rotatedSubjectEffects:status.state?status.state.add(248).readU32():0,
            skippedSubjectEffects:status.state?status.state.add(252).readU32():0};
    };
    try {
        if(Process.arch!=='x64'||Process.pointerSize!==8)throw Error('Unsupported native architecture');
        if(typeof Interceptor.replaceFast!=='function')throw Error('Frida replaceFast is required');
        const assembly=Process.getModuleByName('GameAssembly.dll');
        const addresses={};
        for(const [name,spec] of Object.entries(global54Methods)){
            const address=assembly.base.add(spec.rva);
            const bytes=Array.from(new Uint8Array(address.readByteArray(24))).map(x=>x.toString(16).padStart(2,'0')).join('');
            if(bytes!==spec.bytes)throw Error('Wrong core method signature: '+name);
            addresses[name]=address;
        }
        const state=Memory.alloc(256);state.writeByteArray(new Uint8Array(256));
        for(const [offset,name] of [[8,'target'],[16,'buff'],[24,'subject'],[32,'shield'],[40,'send'],[128,'settle_buff'],
            [160,'formula_return'],[168,'box_return'],[184,'manager'],[192,'effect_item'],[200,'view_world'],
            [208,'entity_view'],[216,'transform'],[224,'set_rotation'],[232,'not_null']])
            state.add(offset).writePointer(addresses[name]);
        const module=new CModule(global54Source,{state});
        // Installed during startup, before any battle state graph is running.
        const original=Interceptor.replaceFast(addresses.check,module.shim);
        state.writePointer(original);
        const listeners=[];
        let settleReplaced=false;
        try{
            const originalSettle=Interceptor.replaceFast(addresses.settle_node,module.shim_settle);
            state.add(120).writePointer(originalSettle);
            status.originalSettle=originalSettle;
            settleReplaced=true;
            listeners.push(Interceptor.attach(addresses.formula,{onEnter:module.on_formula_enter}));
            listeners.push(Interceptor.attach(addresses.box,{onEnter:module.on_effect_box_enter}));
            listeners.push(Interceptor.attach(addresses.effect_view,{onEnter:module.on_effect_view_enter,onLeave:module.on_effect_view_leave}));
        }catch(error){
            for(const listener of listeners)listener.detach();
            if(settleReplaced)Interceptor.revert(addresses.settle_node);
            Interceptor.revert(addresses.check);throw error;
        }
        Interceptor.flush();
        status.module=module;status.state=state;status.original=original;status.listeners=listeners;
        status.installed=true;
    }catch(error){status.error=String(error);}
})();
