// 精确快照 RspProto 全字段（含 sRspData 的 SdpString 结构），确认哪一处置位。
// 以 Pack 侧字段偏移为准：iRspCmdId@0x00 cmdSeq@0x04 pushSeq@0x08 rspCode@0x0C
// sRspData@0x18（Pack 里 lea rax,[rsi+0x18]）

(function () {
  function apply(exportsObj) {
    exportsObj.arm6 = function () {
      var out = { ok: false, note: '' };
      try {
        globalThis.__L6 = [];
        var g = function (n) { return Module.getGlobalExportByName(n); };
        var ga = Process.getModuleByName('GameAssembly.dll');
        var dom = new NativeFunction(g('il2cpp_domain_get'), 'pointer', [])();
        new NativeFunction(g('il2cpp_thread_attach'), 'pointer', ['pointer'])(dom);
        function L(o) { (globalThis.__L6 = globalThis.__L6 || []).push(o); }

        var upFn = ga.base.add(0x294EE30);
        Interceptor.attach(upFn, {
          onEnter: function (args) {
            this.self = args[0];
            this.u = args[1];
          },
          onLeave: function (ret) {
            try {
              var s = this.self;
              if (s.isNull()) { L({ ev: 'self null' }); return; }
              // 全量 dump 0x00..0x30
              var snap = {};
              for (var o = 0; o <= 0x30; o += 8) {
                snap['0x' + o.toString(16)] = s.add(o).readPointer().toString();
              }
              L({
                ev: 'Rsp',
                cmdId: s.add(0x0).readU32(),
                cmdSeq: s.add(0x4).readU32(),
                pushSeq: s.add(0x8).readU32(),
                rspCode: s.add(0xc).readS32(),
                sRspAt18: s.add(0x18).readPointer().toString(),
                sRspAt20: s.add(0x20).readPointer().toString(),
                snap: snap
              });
            } catch (e) { L({ ev: 'err', e: '' + e }); }
          }
        });

        out.ok = true;
        out.note = 'armed6';
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        return JSON.stringify(out);
      }
    };

    exportsObj.dump6 = function () {
      return JSON.stringify({ log: globalThis.__L6 || [] });
    };
  }

  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
