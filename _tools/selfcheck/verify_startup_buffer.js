// Exercise the shipped RPC script; no game process or real native hooks are used.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(process.argv[2] || path.join(__dirname, '../probe_stage312.js'), 'utf8');

function fixture(imageSize = 97517568, options = {}) {
  const state = {hooks: [], writes: 0, singleWrites: 0, loads: [], pcalls: 0, top: 7};
  const offsets = imageSize === 99524608
    ? {load: 0x353F230, pcall: 0x353E250, gettop: 0x353D900, tolstring: 0x353E5C0}
    : {load: 0x1D6CDD0, pcall: 0x1D6BDF0, gettop: 0x1D6B4A0, settop: 0x1D6AED0, tolstring: 0x1D6C160};
  class Pointer {
    constructor(bytes = Buffer.alloc(0), offset = 0) { this.bytes = bytes; this.offset = offset; }
    add(offset) { return new Pointer(this.bytes, this.offset + offset); }
    readPointer() { return new Pointer(Buffer.alloc(8)); }
    isNull() { return this.bytes.length === 0; }
    toString() { return 'fixture-pointer'; }
    writeByteArray(block) {
      state.writes++;
      const bytes = Buffer.from(new Uint8Array(block));
      assert(this.offset + bytes.length <= this.bytes.length);
      bytes.copy(this.bytes, this.offset);
    }
    writeU8() { state.singleWrites++; throw new Error('Per-byte native write on game callback'); }
    readByteArray(size) { return Uint8Array.from(this.bytes.subarray(this.offset, this.offset + size)).buffer; }
    writeU64(value) { this.bytes.writeBigUInt64LE(BigInt(value), this.offset); }
    readU64() { const value = this.bytes.readBigUInt64LE(this.offset); return {toNumber: () => Number(value)}; }
  }
  const ga = {size: imageSize, base: {add: offset => ({offset})},
    getExportByName(name) { assert.equal(name, 'il2cpp_alloc'); return {alloc: true}; }};
  const context = {rpc: {exports: {}},
    Process: {getModuleByName(name) { assert.equal(name, 'GameAssembly.dll'); return ga; }},
    Memory: {alloc: size => new Pointer(Buffer.alloc(size)), allocUtf8String: value => value},
    Interceptor: {attach(address, callbacks) { state.hooks.push(callbacks); }},
    NativeFunction: function (address) {
      if (address.alloc) return size => {
        if (options.allocFailure) throw new Error('Allocation refused');
        state.allocated = size;
        return new Pointer(Buffer.alloc(size, 0xa5));
      };
      if (address.offset === offsets.gettop) return () => state.top;
      if (address.offset === offsets.settop) return (_L, top) => { state.top = top; };
      if (address.offset === offsets.load) return (_L, buffer, length, name) => {
        assert.equal(name, '@rea_probe');
        assert.equal(buffer.bytes.length, 0x20 + length + 8);
        assert(buffer.bytes.subarray(0, 0x20).every(value => value === 0));
        assert(buffer.bytes.subarray(0x20 + length).every(value => value === 0));
        state.loads.push(buffer.bytes.subarray(0x20, 0x20 + length));
        state.top++;
        return options.loadRc || 0;
      };
      if (address.offset === offsets.pcall) return () => { state.pcalls++; return options.pcallRc || 0; };
      if (address.offset === offsets.tolstring) return (_L, _index, size) => {
        const output = Buffer.from(options.loadRc ? 'fixture syntax error' : 'PATCH_OK');
        size.writeU64(output.length); return new Pointer(output);
      };
      throw new Error('Unexpected native function: ' + address.offset);
    }
  };
  vm.runInNewContext(source, context);
  const rpc = context.rpc.exports;
  return {state, rpc, fire(index = 0) { state.hooks[index].onEnter.call({context: {rcx: new Pointer(Buffer.alloc(64))}}); }};
}

let passed = 0;
function test(name, run) { run(); passed++; console.log('PASS ' + name); }
for (const imageSize of [97517568, 99524608]) {
  for (const [label, text] of [['ASCII', 'return "PATCH_OK"'], ['BMP Unicode', '-- 中文\nreturn "测试"'],
      ['embedded NUL', 'a\x00b'], ['large payload', 'a'.repeat(524288)]]) {
    test(imageSize + ': exact bytes/header/tail ' + label, () => {
      const f = fixture(imageSize);
      assert.equal(JSON.parse(f.rpc.attach312()).ok, true);
      assert.equal(JSON.parse(f.rpc.arm312()).ok, true);
      f.rpc.set312(text);
      assert.equal(f.state.loads.length, 0, 'RPC queue must not execute Lua');
      f.fire();
      assert.deepEqual(f.state.loads, [Buffer.from(text, 'utf8')]);
      assert.equal(f.state.writes, 1);
      assert.equal(f.state.singleWrites, 0);
      assert.equal(f.state.pcalls, 1);
      const result = JSON.parse(f.rpc.get312()).result;
      assert.equal(result.sourceBytes, Buffer.byteLength(text));
      assert.equal(result.hex, Buffer.from('PATCH_OK').toString('hex'));
      for (const value of Object.values(result.timingMs)) assert(value >= 0);
      if (imageSize === 97517568) { assert.equal(result.stackRestored, true); assert.equal(f.state.top, 7); }
      f.fire(1); f.fire(2);
      assert.equal(f.state.loads.length, 1, 'success must not reinstall on other callbacks');
    });
  }
  test(imageSize + ': syntax failure retains retry bound and error contract', () => {
    const f = fixture(imageSize, {loadRc: 3});
    f.rpc.attach312(); f.rpc.arm312(); f.rpc.set312('bad lua');
    for (let i = 0; i < 5; i++) f.fire();
    const result = JSON.parse(f.rpc.get312());
    assert.equal(result.attempts, 3); assert.equal(result.result.loadRc, 3);
    assert.equal(result.result.errorHex, Buffer.from('fixture syntax error').toString('hex'));
    assert.equal(f.state.pcalls, 0);
  });
  test(imageSize + ': execution failure remains an error', () => {
    const f = fixture(imageSize, {pcallRc: 2});
    f.rpc.attach312(); f.rpc.arm312(); f.rpc.set312('error()'); f.fire();
    assert.equal(JSON.parse(f.rpc.get312()).result.pcallRc, 2);
  });
  test(imageSize + ': allocation failure never calls loader', () => {
    const f = fixture(imageSize, {allocFailure: true});
    f.rpc.attach312(); f.rpc.arm312(); f.rpc.set312('return 1'); f.fire();
    assert.match(JSON.parse(f.rpc.get312()).result.execErr, /Allocation refused/);
    assert.equal(f.state.loads.length, 0);
  });
  test(imageSize + ': later command replaces source exactly', () => {
    const f = fixture(imageSize);
    f.rpc.attach312(); f.rpc.arm312();
    for (const text of ['return 1', 'return 2']) { f.rpc.set312(text); f.fire(); }
    assert.equal(f.state.loads.length, 2);
    assert.equal(f.state.loads[1].toString(), 'return 2');
  });
}
test('unsupported assembly remains rejected', () => {
  const f = fixture(123);
  assert.equal(JSON.parse(f.rpc.attach312()).ok, false);
  assert.equal(f.state.loads.length, 0);
});
console.log(passed + ' startup buffer checks passed');
