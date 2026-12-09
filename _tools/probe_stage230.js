// 阶段230：RoleInit 已完成，卡点转移到业务首包
//
// 【probe229 决定性读数】
//   SystemData 静态字段区 0x2162427b6c0：
//     m_bGameConnected(0x210)     = 1   ✅
//     m_bRoleInitReceived(0x211)  = 1   ✅
//     m_bRoleInitSent(0x212)      = 1   ✅
//
//   => 客户端的「角色初始化」状态机**已经认为完成**。
//      10101 的重发不是 RoleInit 卡住，而是别的机制（可能是 6 秒心跳式重握手）。
//
// 【那 64% 卡在哪】
//   RoleInit 完成后，正常流程应发业务包：
//       BigMap_GetInit_CS(30601)  —— 主城地图
//       SRPG_GetInit_CS(22401)    —— 战棋初始化
//   但 probe210 证明客户端只发 10001/10101，一条业务包都没发。
//
//   => 说明「RoleInit 完成 → 发业务包」之间还有一道门。
//
// 本探针：把 SystemData 里所有 bool 字段全扫一遍，找出哪个还是 0。
//   思路：0x00~0x250 逐字节读，列出值为 0 的位置，
//   再和 dump.cs 的字段名对照。
(function () {
  function apply(exportsObj) {
    exportsObj.arm230 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L230 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L230.push(o); return o;
      };
      var dumped = false;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        var klass = A(0x582FBB0).readPointer();
        var sf = klass.add(0xb8).readPointer();

        // 在第一次发 10101 之后（RoleInit 已完成）dump 一次
        Interceptor.attach(A(0x16D7A20), {
          onEnter: function () {
            var mid = -1;
            try { mid = this.context.rcx.toInt32(); } catch (e) {}
            if (mid !== 10101 || dumped) return;
            dumped = true;

            // 0x00 ~ 0x260 全扫，记录所有非零字节位置
            var nz = [];
            var zero = [];
            for (var off = 0; off < 0x260; off++) {
              var v = -1;
              try { v = sf.add(off).readU8(); } catch (e) { continue; }
              if (v === 0) zero.push(off);
              else nz.push(off + '=' + v);
            }
            L({ k: 'DUMP', staticFields: sf.toString(),
                nonZero: nz.slice(0, 80),
                zeroCount: zero.length });
          }
        });
        L({ k: 'arm', n: 'DUMP@0x16D7A20 (首次 10101)' });

        out.ok = true;
        out.note = 'armed230(SystemData 全字段扫描)';
        out.log = globalThis.__L230;
        globalThis.__STAT230 = function () { return { dumped: dumped }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L230;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain230 = function () {
      var a = globalThis.__L230 || [];
      globalThis.__L230 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT230 ? globalThis.__STAT230() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
