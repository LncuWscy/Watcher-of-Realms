// Execute paired patches from the client's existing Lua callbacks.
(function () {
  const ga = Process.getModuleByName('GameAssembly.dll');
  function layout() {
    if (ga.size !== 97517568) {
      throw new Error('Unexpected validation client binary size: ' + ga.size);
    }
    return {
      version: '1.6.39.829.1',
      load: 0x1D6CDD0,
      pcall: 0x1D6BDF0,
      gettop: 0x1D6B4A0,
      settop: 0x1D6AED0,
      tolstring: 0x1D6C160,
      tick: 0x1D713C0,
      doInvoke: 0xFE2F30,
      preBroadcast: 0xFE3080,
    };
  }
  const offsets = layout();
  const native = (offset, result, args) =>
    new NativeFunction(ga.base.add(offset), result, args);
  const alloc = new NativeFunction(ga.getExportByName('il2cpp_alloc'), 'pointer', ['ulong']);
  const load = native(offsets.load, 'int', ['pointer', 'pointer', 'int', 'pointer']);
  const pcall = native(offsets.pcall, 'int', ['pointer', 'int', 'int', 'int']);
  const gettop = native(offsets.gettop, 'int', ['pointer']);
  const settop = native(offsets.settop, 'void', ['pointer', 'int']);
  const tolstring = native(offsets.tolstring, 'pointer', ['pointer', 'int', 'pointer']);
  const maxAttempts = 120;
  let pending = null;
  let result = null;
  let attempts = 0;
  let lastError = null;
  let running = false;
  let armed = false;

  function attempt(env, tag) {
    if (pending === null || running || attempts >= maxAttempts) return;
    running = true;
    attempts += 1;
    let luaState = null;
    let top = null;
    const value = {tag, attempt: attempts, stackRestored: true};
    try {
      if (env.isNull()) throw new Error('Lua callback environment is null');
      luaState = env.add(0x10).readPointer();
      if (luaState.isNull()) throw new Error('Lua state is null');
      top = gettop(luaState);
      const bytes = Array.from(unescape(encodeURIComponent(pending)), c => c.charCodeAt(0));
      const size = 0x20 + bytes.length + 8;
      const buffer = alloc(size);
      buffer.writeByteArray(new Uint8Array(size));
      buffer.add(0x20).writeByteArray(bytes);
      value.loadRc = load(luaState, buffer, bytes.length, Memory.allocUtf8String('@dlc_validation'));
      if (value.loadRc === 0) value.pcallRc = pcall(luaState, 0, 1, 0);
      const length = Memory.alloc(8);
      length.writeU64(0);
      const pointer = tolstring(luaState, -1, length);
      const count = length.readU64().toNumber();
      if (!pointer.isNull() && count > 0 && count < 4000000) {
        const bytes = new Uint8Array(pointer.readByteArray(count));
        value.hex = Array.from(bytes,
          byte => byte.toString(16).padStart(2, '0')).join('');
        if (count < 10000) {
          let message = '';
          for (let i = 0; i < bytes.length; i++) message += String.fromCharCode(bytes[i]);
          value.message = message;
        }
      }
    } catch (error) {
      value.execErr = String(error);
    } finally {
      if (luaState !== null && top !== null) {
        try {
          settop(luaState, top);
          value.stackRestored = gettop(luaState) === top;
        } catch (error) {
          value.execErr = 'Stack restore failed: ' + error;
          value.stackRestored = false;
        }
      }
    }

    if (value.loadRc === 0) {
      result = value;
      pending = null;
    } else {
      lastError = value.execErr || value.message
        || ('Lua load/pcall failed: ' + value.loadRc + '/' + value.pcallRc);
      if (attempts >= maxAttempts) {
        result = {
          loadRc: value.loadRc === undefined ? -1 : value.loadRc,
          pcallRc: value.pcallRc === undefined ? -1 : value.pcallRc,
          execErr: lastError,
          stackRestored: value.stackRestored,
        };
        pending = null;
      }
    }
    running = false;
  }

  rpc.exports = {
    attach312() {
      return JSON.stringify({ok: true, version: offsets.version, imageSize: ga.size});
    },
    arm312() {
      if (!armed) {
        Interceptor.attach(ga.base.add(offsets.tick), {
          onEnter() { attempt(this.context.rcx, 'Tick'); },
        });
        Interceptor.attach(ga.base.add(offsets.doInvoke), {
          onEnter() {
            if (pending === null || running || attempts >= maxAttempts) return;
            try { attempt(this.context.rcx.add(0x10).readPointer(), 'DoInvoke'); }
            catch (error) { lastError = String(error); }
          },
        });
        Interceptor.attach(ga.base.add(offsets.preBroadcast), {
          onEnter() {
            if (pending === null || running || attempts >= maxAttempts) return;
            try { attempt(this.context.rcx.add(0x10).readPointer(), 'PreBroadcast'); }
            catch (error) { lastError = String(error); }
          },
        });
        armed = true;
      }
      return JSON.stringify({ok: true, hooks: ['Tick', 'DoInvoke', 'PreBroadcast']});
    },
    set312(source) {
      if (running || pending !== null) throw new Error('Validation command already pending');
      result = null;
      lastError = null;
      attempts = 0;
      pending = source;
      return JSON.stringify({ok: true, len: source.length});
    },
    cancel312() {
      if (running) return JSON.stringify({cancelled: false});
      const cancelled = pending !== null;
      pending = null;
      return JSON.stringify({cancelled});
    },
    get312() { return JSON.stringify({attempts, lastError, result}); },
  };
})();
