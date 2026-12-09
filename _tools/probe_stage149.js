// 阶段149：决定性干预 —— 把游戏服 socket 切到同步读路径
//
// 【本轮已确立的完整因果链（全部实测）】
//
//   probe148（本质突破）：
//     e4e  = 3786   进入 Connected 分支的 m_bEnableBlockRead 判定 3786 次
//     e4e0 = 1846   blockRead == 0  （异步路径）
//     e4e1 = 1940   blockRead == 1  （同步路径）
//     rcv  = 3      Socket.Receive 同步读被真正发起 3 次
//     imp  = 3      读到数据后交付 3 次
//     bytes= [117,37,117]  ← 正好是登录服那三个包
//
//   => 两个 socket 走两条完全不同的读路径，且**只有同步路径真的工作**。
//
//   Connected 分支（0x21FD97B）的真实分叉：
//     0x21FD97B  cmp byte[rdi+0x49],0 / jne 0x21FDC9A   _bRecvFailed!=0 -> 错误清算
//     0x21FD985  cmp byte[rdi+0x4E],0
//     0x21FD989  je  0x21FDC84                          ★ blockRead==0 -> 异步
//     0x21FD98F  ...（同步段）...
//     0x21FDAFC  call Socket.Receive                     ★ 同步阻塞读，实测有效
//     0x21FDB24  call receiveCallback_imp                读后交付
//
//   异步段（0x21FDC84）：
//     0x21FDC84  lea r15,[...]
//     0x21FDC90  call 0x21FCFF0                         HandleReturnMessage  ← 只销队列
//     0x21FDC95  jmp  0x21FE55D                          ★ 跳过 readData
//
//   Update 里唯一调用 readData（= 发起 BeginReceive）的地方：
//     0x21FE546  cmp byte[rdi+0x4E],0
//     0x21FE54A  jne 0x21FE556      blockRead!=0 -> 跳过
//     0x21FE551  call 0x21FC950     ← readData
//   但 Connected 异步段在 0x21FDC95 就 jmp 到 0x21FE55D，**根本到不了 0x21FE546**。
//
//   于是形成闭环死锁（与 probe143 gate=0 / rd=0、probe140 net=3 完全吻合）：
//     blockRead==0 -> 走异步 -> 不调 readData -> 不发起 BeginReceive
//                  -> receiveCallback 永不触发 -> _lReturnMsg 永空
//                  -> HandleReturnMessage 空转 -> 服务端握手包永远没人读
//
// 【本探针的干预】
//   在 0x21FD985 的 cmp 执行前，把 blockRead 从 0 改成 1，
//   让游戏服 socket 改走那条已被证明有效的同步 Receive 路径。
//
//   这是**可逆的内存改写**（只在进程内），不碰任何文件；
//   关掉本探针即恢复原状。WOR_FIX149=0 时只观测不改。
//
// 挂 2 点（同函数远距 0x19F，避免密集 hook 覆写）：
//   CHK  0x21FD985  cmp byte[rdi+0x4E]   观测 + 必要时改写
//   DLV  0x21FDB24  call receiveCallback_imp  验证是否开始交付数据
(function () {
  function apply(exportsObj) {
    exportsObj.arm149 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L149 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L149.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var FIX = !(fixMode === false || fixMode === 'false' || fixMode === 0 || fixMode === '0');

      var ga = null;
      var c = { chk: 0, was0: 0, was1: 0, fixed: 0, dlv: 0 };
      var fixedSocks = [];
      var dlvBytes = [];
      var dlvSocks = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① blockRead 判定 + 强制切同步
        try {
          Interceptor.attach(A(0x21FD985), {
            onEnter: function () {
              c.chk++;
              var self = this.context.rdi;
              var v = u8(self, 0x4e);
              if (v === 0) c.was0++; else if (v === 1) c.was1++;

              if (FIX && v === 0) {
                try {
                  self.add(0x4e).writeU8(1);
                  c.fixed++;
                  var sk = 0;
                  try { sk = self.toInt32(); } catch (e) {}
                  if (fixedSocks.indexOf(sk) < 0 && fixedSocks.length < 8) {
                    fixedSocks.push(sk);
                    L({ k: 'FIX-TO-SYNC', sockHex: '0x' + (sk >>> 0).toString(16),
                      from: 0, to: 1, n: c.fixed });
                  }
                } catch (e) {
                  if (c.fixed < 3) L({ k: 'fix-fail', e: '' + e });
                }
              }
              if (c.chk <= 6) {
                L({ k: 'CHK', n: c.chk, blockRead: v, fix: FIX, tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'CHK@0x21FD985 (blockRead 判定/改写)', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'chk', e: '' + e }); }

        // ② 交付验证
        try {
          Interceptor.attach(A(0x21FDB24), {
            onEnter: function () {
              c.dlv++;
              var n = -1;
              try { n = this.context.r8.toInt32(); } catch (e) {}
              var self = this.context.rdi;
              var sk = 0;
              try { sk = self.toInt32(); } catch (e) {}
              if (dlvBytes.length < 20) dlvBytes.push(n);
              if (dlvSocks.indexOf(sk) < 0 && dlvSocks.length < 8) dlvSocks.push(sk);
              if (c.dlv <= 12) {
                L({ k: 'DELIVER', n: c.dlv, bytes: n,
                  sockHex: '0x' + (sk >>> 0).toString(16), tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'DLV@0x21FDB24' });
        } catch (e) { L({ k: 'arm-fail', n: 'dlv', e: '' + e }); }

        out.ok = true;
        out.note = 'armed149(强制同步读) ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L149;
        globalThis.__STAT149 = function () {
          return { chk: c.chk, was0: c.was0, was1: c.was1, fixed: c.fixed,
                   dlv: c.dlv, fixedSocks: fixedSocks.slice(0, 8),
                   bytes: dlvBytes.slice(0, 20), dlvSocks: dlvSocks.slice(0, 8) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L149;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain149 = function () {
      var a = globalThis.__L149 || [];
      globalThis.__L149 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT149 ? globalThis.__STAT149() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
