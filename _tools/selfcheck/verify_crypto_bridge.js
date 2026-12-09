// Run the real RPC source against a fake loader; never attach to a game.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../../WOR_Offline/server/wor_rpc.js'), 'utf8');

function fixture(size = 97517568) {
  const state = {loaded: false, missing: null, calls: [], lookups: []};
  class Pointer {
    constructor(bytes = Buffer.alloc(0), offset = 0) { this.bytes = bytes; this.offset = offset; }
    add(offset) { return new Pointer(this.bytes, this.offset + offset); }
    isNull() { return this.bytes.length === 0; }
    writeU8(value) { this.bytes[this.offset] = value; }
    readU8() { return this.bytes[this.offset]; }
    writePointer(value) { this.pointer = value; }
    readPointer() { return this.pointer; }
  }
  const ga = {name: 'GameAssembly.dll', size, base: {
    add() { throw new Error('Forbidden IL2CPP thunk fallback'); }
  }};
  const xlua = {getExportByName(name) {
    state.lookups.push(name);
    if (name === state.missing) throw new Error('Export not loaded: ' + name);
    assert(['AESEncrypt', 'AESDecrypt'].includes(name));
    return 'xlua.dll!' + name;
  }};
  const context = {
    rpc: {exports: {}},
    Process: {
      enumerateModules() { return [ga]; },
      getModuleByName(name) {
        assert.equal(name, 'xlua.dll');
        if (!state.loaded) throw new Error('Module not loaded');
        return xlua;
      }
    },
    ptr: () => new Pointer(),
    Memory: {alloc: size => new Pointer(Buffer.alloc(size))},
    NativeFunction: function (address, result, args) {
      assert(state.loaded, 'native calls must wait for the DLL');
      assert(address.startsWith('xlua.dll!'), 'never invoke managed wrappers from RPC');
      assert.equal(result, 'int');
      assert.equal(Array.from(args).join(','), 'pointer,int,pointer');
      return (src, length, output) => {
        state.calls.push(address);
        const bytes = Buffer.from(src.bytes.subarray(src.offset, src.offset + length));
        output.writePointer(new Pointer(bytes.map(byte => byte ^ 0x55)));
        return length;
      };
    }
  };
  vm.runInNewContext(source, context);
  return {state, rpc: context.rpc.exports};
}

let passed = 0;
function test(name, run) { run(); passed++; console.log('PASS ' + name); }

for (const size of [97517568, 99524608]) {
  test(size + ': missing DLL never calls an IL2CPP fallback', () => {
    const {rpc, state} = fixture(size);
    assert.throws(() => rpc.encrypt('70726f6265'), /Module not loaded/);
    assert.throws(() => rpc.decrypt('00'), /Module not loaded/);
    assert.equal(state.calls.length, 0);
  });
  test(size + ': readiness retries without encrypting or loading a DLL', () => {
    const {rpc, state} = fixture(size);
    assert.equal(JSON.parse(rpc.cryptoready()).ready, false);
    state.loaded = true;
    assert.equal(JSON.parse(rpc.cryptoready()).ready, true);
    assert.equal(state.calls.length, 0);
    assert(state.lookups.includes('AESEncrypt') && state.lookups.includes('AESDecrypt'));
  });
  test(size + ': missing export fails closed and can recover', () => {
    const {rpc, state} = fixture(size);
    state.loaded = true;
    state.missing = 'AESDecrypt';
    assert.equal(JSON.parse(rpc.cryptoready()).ready, false);
    assert.throws(() => rpc.decrypt('01'), /Export not loaded/);
    assert.equal(state.calls.length, 0);
    state.missing = null;
    assert.equal(JSON.parse(rpc.cryptoready()).ready, true);
  });
  test(size + ': crypto uses only native exports and preserves the RPC response contract', () => {
    const {rpc, state} = fixture(size);
    state.loaded = true;
    const input = '00010203ff41';
    const encrypted = JSON.parse(rpc.encrypt(input));
    assert.equal(encrypted.rc, 6);
    assert.equal(encrypted.len, 6);
    const decrypted = JSON.parse(rpc.decrypt(encrypted.hex));
    assert.equal(decrypted.hex, input);
    assert.equal(state.calls.join(','), 'xlua.dll!AESEncrypt,xlua.dll!AESDecrypt');
  });
}
test('unknown client layout is rejected before native calls', () => {
  const {rpc, state} = fixture(123);
  state.loaded = true;
  assert.equal(JSON.parse(rpc.cryptoready()).ready, false);
  assert.throws(() => rpc.encrypt('00'), /Unsupported GameAssembly/);
  assert.throws(() => rpc.decrypt('00'), /Unsupported GameAssembly/);
  assert.equal(state.calls.length, 0);
});
console.log(passed + ' crypto bridge tests passed');
