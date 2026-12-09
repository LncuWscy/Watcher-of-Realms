// 阶段84：修正 CheckUpgrade_SC 字段观测 —— 读 [rbp+0xb8]（Unpack 输出对象）
//
// 反汇编纠正（HandleMessage 0xFD20A0）：
//   0xFD2250  call 0x181aab640   ← Unpack（ReturnMsg → CheckUpgrade_SC）
//   0xFD2255  test al, al
//   0xFD225D  test rsi, rsi
//   之后 [rbp+0xb8] = CheckUpgrade_SC 对象
//
// 之前 probe61 挂 0xFD21F8（mov rsi,[rax+0xf0]），但那个 rax 是 Handler(this)，
// 不是 CheckUpgrade_SC。读错对象导致观测失效。
//
// 本探针：hook 0xFD2255（Unpack 之后），读 [rbp+0xb8] 的 CheckUpgrade_SC 字段。
(function () {
  function apply(exportsObj) {
    exportsObj.arm84 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L84 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L84.push(o); return o; };

      var ga = null;
      var hit = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // hook 0xFD2255（Unpack 后 test al,al），读 [rbp+0xb8]
        Interceptor.attach(A(0xFD2255), {
          onEnter: function () {
            try {
              hit++;
              var obj = this.context.rbp.add(0xb8).readPointer();
              var rec = { k: 'CU-OBJ', n: hit, ptr: obj.isNull() ? 'NULL' : obj.toString() };
              if (!obj.isNull()) {
                var fields = {
                  0x10: 'iZoneId', 0x18: 'sClientVersion', 0x28: 'vResPatch',
                  0x38: 'vResVersion', 0x48: 'vConnServer', 0x58: 'iRetryNum',
                  0x60: 'sSignature', 0x70: 'vFaceCdnHost', 0x80: 'sActivityPictureAddr',
                  0x90: 'sCdnVersion', 0xA0: 'sApkUpdateAddr', 0xB0: 'sForceVersion',
                  0xC0: 'sFaceCdnHost2', 0xD0: 'sFaceUploadHost', 0xE0: 'sPhotoCdnHost',
                  0xF0: 'sForceUpdateUrl', 0x100: 'vBattleProxy', 0x110: 'sExt'
                };
                for (var off in fields) {
                  try {
                    var v = obj.add(parseInt(off)).readPointer();
                    rec[fields[off]] = v.isNull() ? 'NULL' : v.toString();
                  } catch (e) { rec[fields[off]] = 'ERR'; }
                }
              }
              if (hit <= 10) L(rec);
            } catch (e) { L({ k: 'err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'CheckUpgrade_SC字段(rbp+b8)', rva: '0xfd2255' });

        out.ok = true;
        out.note = 'armed84';
        out.log = globalThis.__L84;
        globalThis.__STAT84 = function () { return { hit: hit }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L84;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain84 = function () {
      var a = globalThis.__L84 || [];
      globalThis.__L84 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT84 ? globalThis.__STAT84() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
