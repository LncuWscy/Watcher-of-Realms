// 阶段229：直读 SystemData 的三个 RoleInit 标志 + 强制置位
//
// 【元数据实证（script.json ScriptMetadata）】
//   SystemData_TypeInfo @ 0x582FBB0   (SystemData_c*)
//
// 【dump.cs 字段】
//   public static bool m_bGameConnected;      // 0x210
//   public static bool m_bRoleInitReceived;   // 0x211   ← 决定是否重发 10101
//   public static bool m_bRoleInitSent;       // 0x212
//
// il2cpp 静态字段布局：
//   Il2CppClass.static_fields (+0xB8) -> 静态字段块首地址
//   字段偏移直接加在 static_fields 上。
//
// 本探针：
//   ① 读 SystemData.<class>->static_fields + 0x210/0x211/0x212
//   ② 可选强制把 m_bRoleInitReceived 置 true（WOR_FORCE_ROLEINIT=1）
//      → 若界面推进，则确认卡点就是这一位
(function () {
  function apply(exportsObj) {
    exportsObj.arm229 = function (forceMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L229 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L229.push(o); return o;
      };
      var FORCE = !(forceMode === false || forceMode === 'false' ||
                    forceMode === 0 || forceMode === '0');
      var c = { reads: 0, forced: 0 };
      var last = null;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // SystemData_TypeInfo 是一个存放 Il2CppClass* 的全局槽
        var typeInfoSlot = A(0x582FBB0);
        var klass = null;
        try { klass = typeInfoSlot.readPointer(); } catch (e) {}

        var sf = null;
        try {
          if (klass && !klass.isNull()) {
            // Il2CppClass.static_fields 在 +0xB8
            sf = klass.add(0xb8).readPointer();
          }
        } catch (e) {}

        L({ k: 'LOCATE', typeInfo: typeInfoSlot.toString(),
            klass: (klass && !klass.isNull()) ? klass.toString() : 'NULL',
            staticFields: (sf && !sf.isNull()) ? sf.toString() : 'NULL' });

        function readFlags() {
          var o = { gameConnected: -1, roleInitReceived: -1, roleInitSent: -1 };
          try {
            if (sf && !sf.isNull()) {
              o.gameConnected = sf.add(0x210).readU8();
              o.roleInitReceived = sf.add(0x211).readU8();
              o.roleInitSent = sf.add(0x212).readU8();
            }
          } catch (e) {}
          return o;
        }

        function forceReceived() {
          try {
            if (sf && !sf.isNull()) {
              sf.add(0x211).writeU8(1);
              c.forced++;
              return true;
            }
          } catch (e) {}
          return false;
        }

        // 每次发 10101 时读一次
        Interceptor.attach(A(0x16D7A20), {
          onEnter: function () {
            var mid = -1;
            try { mid = this.context.rcx.toInt32(); } catch (e) {}
            if (mid === 10101) {
              c.reads++;
              last = readFlags();
              if (c.reads <= 6) {
                L({ k: 'FLAGS@SEND-10101', n: c.reads,
                    gameConnected: last.gameConnected,
                    roleInitReceived: last.roleInitReceived,
                    roleInitSent: last.roleInitSent });
              }
              if (FORCE && last.roleInitReceived === 0) {
                var ok = forceReceived();
                L({ k: 'FORCE', n: c.forced, ok: ok });
              }
            }
          }
        });
        L({ k: 'arm', n: 'SEND@0x16D7A20', force: FORCE });

        out.ok = true;
        out.note = 'armed229(SystemData 标志) force=' + FORCE;
        out.log = globalThis.__L229;
        globalThis.__STAT229 = function () {
          return { reads: c.reads, forced: c.forced, last: last };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L229;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain229 = function () {
      var a = globalThis.__L229 || [];
      globalThis.__L229 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT229 ? globalThis.__STAT229() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
