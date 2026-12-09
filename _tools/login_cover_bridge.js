// Serialize login artwork on the game's Tick and restore the native Lua stack.
(function () {
  const ga = Process.getModuleByName('GameAssembly.dll');
  if (ga.size !== 97517568) throw new Error('Unexpected login-cover client binary');
  const native = (offset, result, args) => new NativeFunction(ga.base.add(offset), result, args,
    {scheduling: 'exclusive'});
  const load = native(0x1D6CDD0, 'int', ['pointer', 'pointer', 'int', 'pointer']);
  const pcall = native(0x1D6BDF0, 'int', ['pointer', 'int', 'int', 'int']);
  const gettop = native(0x1D6B4A0, 'int', ['pointer']);
  const settop = native(0x1D6AED0, 'void', ['pointer', 'int']);
  const tolstring = native(0x1D6C160, 'pointer', ['pointer', 'int', 'pointer']);
  let pending = null, result = null, running = false, armed = false;
  function execute(env) {
    if (pending === null || running) return;
    const source = pending;
    pending = null;
    running = true;
    let L = null, top = null;
    const value = {tag: 'Tick'};
    try {
      L = env.add(0x10).readPointer();
      top = gettop(L);
      const bytes = Array.from(unescape(encodeURIComponent(source)), c => c.charCodeAt(0));
      // The wrapper reads byte-array payload at +0x20; no managed allocation is
      // needed for this synchronous call, and no IL2CPP allocator enters RPC.
      const buffer = Memory.alloc(0x20 + bytes.length + 8);
      buffer.writeByteArray(new Uint8Array(0x20 + bytes.length + 8));
      buffer.add(0x20).writeByteArray(bytes);
      value.loadRc = load(L, buffer, bytes.length, Memory.allocUtf8String('@login_artwork'));
      if (value.loadRc === 0) value.pcallRc = pcall(L, 0, 1, 0);
      const length = Memory.alloc(8);
      length.writeU64(0);
      const pointer = tolstring(L, -1, length);
      const count = length.readU64().toNumber();
      if (!pointer.isNull() && count > 0 && count < 4000000) {
        value.hex = Array.from(new Uint8Array(pointer.readByteArray(count)),
          byte => byte.toString(16).padStart(2, '0')).join('');
      }
    } catch (error) {
      value.execErr = String(error);
    } finally {
      if (L !== null && top !== null) {
        try { settop(L, top); value.stackRestored = gettop(L) === top; }
        catch (error) { value.execErr = 'Stack restore failed: ' + error; }
      }
      result = value;
      running = false;
    }
  }
  Object.assign(rpc.exports, {
    attach312() { return JSON.stringify({ok: true, version: 'login-artwork-tick'}); },
    arm312() {
      if (!armed) {
        Interceptor.attach(ga.base.add(0x1D713C0), {
          onEnter() { execute(this.context.rcx); }
        });
        armed = true;
      }
      return JSON.stringify({ok: true});
    },
    set312(source) {
      if (running || pending !== null) throw new Error('Login artwork command already pending');
      result = null; pending = source;
      return JSON.stringify({ok: true});
    },
    get312() { return JSON.stringify({result}); }
  });
})();
