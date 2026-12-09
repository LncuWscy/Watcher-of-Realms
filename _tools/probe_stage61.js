// 阶段61：hook CheckUpgrade HandleMessage 的关键字段访问，确认缺字段是否 NULL
//
// 关键怀疑：bt_checkupgrade() 只填了 3 个字段（iZoneId/sClientVersion/vConnServer），
// 其余 15 个 StringWrapper/XList 字段缺省。Unpack 后这些字段可能是 NULL，
// HandleMessage 访问 NULL 字段（如 0xFD21F8 mov rsi,[rax+0xf0]）时崩溃。
//
// 本探针：hook HandleMessage(0xFD20A0) 入口，读 CheckUpgrade_SC 对象（第二参数 rdx）
//   的各字段偏移，看哪些是 NULL。
(function () {
  function apply(exportsObj) {
    exportsObj.arm61 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L61 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L61.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // HandleMessage(this=rcx, retMsg=rdx)。但实际签名是 HandleMessage(ReturnMsg retMsg)
        // 需要确认参数布局。先挂 0xFD2250（Unpack 调用）之前，读 Unpack 的输出对象。
        // 更简单：hook 0xFD21F8（mov rsi,[rax+0xf0]），此时 rax = CheckUpgrade_SC 对象
        Interceptor.attach(A(0xFD21F8), {
          onEnter: function () {
            try {
              var obj = this.context.rax;
              var rec = { k: 'CU-OBJ', ptr: obj.toString() };
              // 读所有字段偏移，看哪些 NULL
              var fields = {
                0x10: 'iZoneId(uint)',
                0x18: 'sClientVersion',
                0x28: 'vResPatch',
                0x38: 'vResVersion',
                0x48: 'vConnServer',
                0x58: 'iRetryNum(uint)',
                0x60: 'sSignature',
                0x70: 'vFaceCdnHost',
                0x80: 'sActivityPictureAddr',
                0x90: 'sCdnVersion',
                0xA0: 'sApkUpdateAddr',
                0xB0: 'sForceVersion',
                0xC0: 'sFaceCdnHost',
                0xD0: 'sFaceUploadHost',
                0xE0: 'sPhotoCdnHost',
                0xF0: 'sForceUpdateUrl',
                0x100: 'vBattleProxy',
                0x110: 'sExt'
              };
              for (var off in fields) {
                try {
                  var v = obj.add(parseInt(off)).readPointer();
                  rec[fields[off]] = v.isNull() ? 'NULL' : v.toString();
                } catch (e) {
                  rec[fields[off]] = 'ERR';
                }
              }
              L(rec);
            } catch (e) { L({ k: 'err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'CheckUpgrade_SC 字段观测', rva: '0xFD21F8' });

        out.ok = true;
        out.note = 'armed61';
        out.log = globalThis.__L61;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L61;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain61 = function () {
      var a = globalThis.__L61 || [];
      globalThis.__L61 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
