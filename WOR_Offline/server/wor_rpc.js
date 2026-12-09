// WOR RPC 加密器 —— 让游戏进程自己加密/解密任意数据
// 用途：私服需要发送加密回包时，调用进程内的 NetworkUtils.AESEncrypt。
// IL2CPP extern 方法签名：int AESEncrypt(IntPtr src, int srcLen, out IntPtr outData)
//   rcx = src, edx = srcLen, r8 = &outData
//   outData 是 malloc 出来的缓冲区，需要 il2cpp_free 或 free 释放（此处不释放，量小可忽略）

function getGameAssembly() {
  var mods = Process.enumerateModules();
  for (var i = 0; i < mods.length; i++) {
    if (/gameassembly/i.test(mods[i].name)) return mods[i];
  }
  throw new Error('找不到 GameAssembly');
}

function getCryptoLayout(ga) {
  // Process modules expose PE SizeOfImage rather than the file length.
  if (ga.size === 99524608) {
    return { version: '1.6.46.841.1' };
  }
  if (ga.size !== 97517568) {
    throw new Error('Unsupported GameAssembly SizeOfImage: ' + ga.size);
  }
  return { version: '1.6.39.829.1' };
}

function getCryptoExport(name) {
  // Missing native exports mean "not ready", never a call to the IL2CPP thunk.
  // Its lazy P/Invoke resolver can trigger GC on the unregistered RPC thread.
  return Process.getModuleByName('xlua.dll').getExportByName(name);
}

rpc.exports = {
  cryptoready: function () {
    try {
      var crypto = getCryptoLayout(getGameAssembly());
      getCryptoExport('AESEncrypt');
      getCryptoExport('AESDecrypt');
      return JSON.stringify({ ready: true, version: crypto.version });
    } catch (e) {
      return JSON.stringify({ ready: false, note: String(e) });
    }
  },

  encrypt: function (hexString) {
    var bytes = [];
    for (var i = 0; i < hexString.length; i += 2) {
      bytes.push(parseInt(hexString.substr(i, 2), 16));
    }
    var ga = getGameAssembly();
    getCryptoLayout(ga);
    // Call xlua directly. Going through the IL2CPP P/Invoke thunk may resolve
    // the native export for the first time on Frida's RPC thread, corrupting
    // runtime state during early login on 1.6.46.
    var enc = getCryptoExport('AESEncrypt');

    var src = Memory.alloc(bytes.length);
    for (var i = 0; i < bytes.length; i++) src.add(i).writeU8(bytes[i]);

    var outPtrBuf = Memory.alloc(8);
    outPtrBuf.writePointer(ptr(0));

    var fenc = new NativeFunction(enc, 'int', ['pointer', 'int', 'pointer']);
    var rc = fenc(src, bytes.length, outPtrBuf);
    var outP = outPtrBuf.readPointer();
    var outLen = outP.isNull() ? 0 : rc;
    var res = '';
    if (!outP.isNull() && outLen > 0) {
      for (var i = 0; i < outLen; i++) {
        res += ('0' + outP.add(i).readU8().toString(16)).slice(-2);
      }
    }
    return JSON.stringify({ rc: rc, len: outLen, hex: res });
  },

  decrypt: function (hexString) {
    var bytes = [];
    for (var i = 0; i < hexString.length; i += 2) {
      bytes.push(parseInt(hexString.substr(i, 2), 16));
    }
    var ga = getGameAssembly();
    getCryptoLayout(ga);
    var dec = getCryptoExport('AESDecrypt');
    var src = Memory.alloc(bytes.length);
    for (var i = 0; i < bytes.length; i++) src.add(i).writeU8(bytes[i]);
    var outPtrBuf = Memory.alloc(8);
    outPtrBuf.writePointer(ptr(0));
    var fdec = new NativeFunction(dec, 'int', ['pointer', 'int', 'pointer']);
    var rc = fdec(src, bytes.length, outPtrBuf);
    var outP = outPtrBuf.readPointer();
    // 解密返回的 rc 就是明文长度
    var outLen = 0;
    if (!outP.isNull() && rc > 0) {
      outLen = rc;
    }
    var res = '';
    if (!outP.isNull() && outLen > 0) {
      for (var i = 0; i < outLen; i++) {
        res += ('0' + outP.add(i).readU8().toString(16)).slice(-2);
      }
    }
    return JSON.stringify({ rc: rc, len: outLen, hex: res });
  }
};
