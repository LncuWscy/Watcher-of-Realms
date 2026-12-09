// 阶段197：确认 m_lGameServerProxyIP 的填充来源 + 强制塞入代理项
//
// 【已完全锁定的根因】
//   Player.log: ArgumentOutOfRangeException at NetworkUtils.OnGameSocketConnect
//   probe194 : 0x16D3B5B 处 idx=0 / len=0                       ← 必越界
//   probe195 : 对象是 GameServerConfig，其 +0x10 = LoginServerInfo
//   dump.cs  : LoginServerInfo
//                +0xD0  m_lGameServerProxyIP    List<string>      ← 空
//                +0xD8  m_lGameServerProxyPort  List<int>         ← 空
//   probe196 : patch 两处 jae 跳过越界后，异常从 ArgumentOutOfRange
//             变成 NullReferenceException（同一函数）—— 说明只是把「越界」
//             换成了「取到 null」，真正的修法是**让这两个列表非空**。
//
// 【本探针】不碰代码，直接往 List 里塞一项：
//   m_lGameServerProxyIP   加 "127.0.0.1"
//   m_lGameServerProxyPort 加 4106
//
// 实现要点（il2cpp List<T> 内存布局）：
//   +0x10 T[] _items     （数组对象，元素起点 +0x20）
//   +0x18 int _size
//   只要 _size < _items.Length，就可以原地写元素并加大 _size，
//   完全不调用任何托管方法。
//
// 字符串：il2cpp 的 System.String 布局是
//   +0x10 int length, +0x14 wchar_t[] chars (UTF-16LE)
//   手工造一个即可（不注册 GC 也可被读取，短生命周期足够）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm197 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L197 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L197.push(o); return o;
      };
      var FIX = !(fixMode === false || fixMode === 'false' || fixMode === 0 || fixMode === '0');
      var c = { seen: 0, filled: 0 };

      // 找到一个可用的 System.String 类指针（从已知字符串对象借）
      var strKlass = null;

      function readStr(p) {
        try {
          if (!p || p.isNull()) return null;
          var len = p.add(0x10).readS32();
          if (len <= 0 || len > 4096) return null;
          var s = '';
          for (var i = 0; i < len; i++) {
            s += String.fromCharCode(p.add(0x14 + i * 2).readU16());
          }
          return s;
        } catch (e) {
          return null;
        }
      }

      function makeStr(text, proto) {
        // proto：任一已知 System.String 实例，用来借 klass
        try {
          var k = proto.readPointer();
          var len = text.length;
          var total = 0x14 + (len + 1) * 2;
          var p = Memory.alloc(total + 16);
          p.writePointer(k);
          p.add(0x10).writeS32(len);
          for (var i = 0; i < len; i++) {
            p.add(0x14 + i * 2).writeU16(text.charCodeAt(i));
          }
          p.add(0x14 + len * 2).writeU16(0);
          return p;
        } catch (e) {
          return null;
        }
      }

      function listFillStr(listPtr, text) {
        try {
          if (!listPtr || listPtr.isNull()) return 'list-null';
          var items = listPtr.add(0x10).readPointer();
          var size = listPtr.add(0x18).readS32();
          if (items.isNull()) return 'items-null';
          var cap = items.add(0x18).readS32();
          if (cap <= 0) return 'cap0';
          // 元素起点：数组对象 +0x20
          var elem0 = items.add(0x20);
          // 借第一个元素的 klass（若为空则无法造串）
          var proto = elem0.readPointer();
          if (!proto || proto.isNull()) {
            // 退而求其次：从 list 里已有的其它字符串借，或放弃
            return 'no-proto';
          }
          var s = makeStr(text, proto);
          if (!s) return 'mk-fail';
          if (size >= 1) {
            // 已经有一项：直接改写第 0 项
            elem0.writePointer(s);
          } else {
            elem0.writePointer(s);
            listPtr.add(0x18).writeS32(1);
          }
          return 'ok';
        } catch (e) {
          return 'EXC ' + e;
        }
      }

      function listFillInt(listPtr, value) {
        try {
          if (!listPtr || listPtr.isNull()) return 'list-null';
          var items = listPtr.add(0x10).readPointer();
          var size = listPtr.add(0x18).readS32();
          if (items.isNull()) return 'items-null';
          var cap = items.add(0x18).readS32();
          if (cap <= 0) return 'cap0';
          items.add(0x20).writeS32(value);
          if (size < 1) listPtr.add(0x18).writeS32(1);
          return 'ok';
        } catch (e) {
          return 'EXC ' + e;
        }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 在 OnGameSocketConnect 取代理列表之前抓 LoginServerInfo
        Interceptor.attach(A(0x16D387E), {
          onEnter: function () {
            c.seen++;
            var cfg = this.context.rax;
            var info = null;
            try { info = cfg.add(0x10).readPointer(); } catch (e) {}
            if (!info || info.isNull()) {
              if (c.seen <= 4) L({ k: 'NO-INFO', n: c.seen });
              return;
            }
            var ipList = null, portList = null, lenIP = -1, lenPort = -1;
            try { ipList = info.add(0xd0).readPointer(); } catch (e) {}
            try { portList = info.add(0xd8).readPointer(); } catch (e) {}
            try { if (ipList && !ipList.isNull()) lenIP = ipList.add(0x18).readS32(); } catch (e) {}
            try { if (portList && !portList.isNull()) lenPort = portList.add(0x18).readS32(); } catch (e) {}

            if (c.seen <= 4) {
              L({ k: 'LIST-STATE', n: c.seen, lenIP: lenIP, lenPort: lenPort });
            }

            if (FIX && (lenIP === 0 || lenPort === 0)) {
              var r1 = listFillStr(ipList, '127.0.0.1');
              var r2 = listFillInt(portList, 4106);
              c.filled++;
              L({ k: 'FILL', n: c.filled, ip: r1, port: r2 });
            }
          }
        });
        L({ k: 'arm', n: 'FILL@0x16D387E', fix: FIX });

        out.ok = true;
        out.note = 'armed197(代理列表填充) ' + (FIX ? 'FIX-ON' : 'OBSERVE');
        out.log = globalThis.__L197;
        globalThis.__STAT197 = function () {
          return { seen: c.seen, filled: c.filled };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L197;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain197 = function () {
      var a = globalThis.__L197 || [];
      globalThis.__L197 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT197 ? globalThis.__STAT197() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
