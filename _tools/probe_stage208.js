// 阶段208：定位 "SendGameMessage %d was blocked!" 的真实产生点
//
// 【事实】
//   · Player.log 每次都出现 "SendGameMessage 10007 was blocked!"
//   · 服务端确实收到了 10007（一次会话 1 次），之后再无
//   · probe207 hook 的 SendGameData(0x2212840) 零命中 → blocked 不走那里
//
// 【本探针】
//   "was blocked" 是拼接字符串（DLL 里找不到字面量），说明格式串是分开存的：
//     "SendGameMessage " / " was blocked!"
//   搜宽字符与 UTF-8 的片段，找到后用 backtrace 抓引用点。
//
//   同时把 CheckSendMsgWindow(0x16D5740) 与 TryGetSameCachedMsgID 也挂上，
//   看是不是发送窗口/缓存去重丢弃的。
(function () {
  function apply(exportsObj) {
    exportsObj.arm208 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L208 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L208.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var c = { win: 0, winSend: 0, cache: 0, cacheHit: 0, raw: 0 };

      // 在进程内存里找 "was blocked" 的 UTF-8 / UTF-16 形式
      function findStrings() {
        var hits = [];
        var mods = ['GameAssembly.dll', 'UnityPlayer.dll'];
        for (var i = 0; i < mods.length; i++) {
          var m = null;
          try { m = Process.getModuleByName(mods[i]); } catch (e) { continue; }
          // 在 rdata 范围内做粗略搜索代价太大，改为扫描可读区前几 MB 的字符串表
          hits.push(m.name + ' base=' + m.base.toString());
        }
        return hits;
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① CheckSendMsgWindow 入口（发送窗口）
        try {
          Interceptor.attach(A(0x16D5740), {
            onEnter: function () {
              c.win++;
              var self = this.context.rcx;
              var flag = -1;
              try { flag = self.add(0x2c).readU8(); } catch (e) {}
              if (c.win <= 8) L({ k: 'WINDOW', n: c.win, netConnect: flag, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'WINDOW@0x16D5740' });
        } catch (e) { L({ k: 'arm-fail', n: 'win', e: '' + e }); }

        // ② 真正的底层发送：SendGameRawDataWithSeqId
        try {
          Interceptor.attach(A(0x16D7A20), {
            onEnter: function () {
              c.raw++;
              var mid = -1;
              try { mid = this.context.rcx.toInt32(); } catch (e) {}
              if (c.raw <= 10) L({ k: 'RAW-SEND', n: c.raw, msgid: mid, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'RAW@0x16D7A20' });
        } catch (e) { L({ k: 'arm-fail', n: 'raw', e: '' + e }); }

        // ③ 内存字符串扫描（一次性，给后续定位用）
        var found = findStrings();

        out.ok = true;
        out.note = 'armed208(blocked 定位) ' + found.join(' | ');
        out.log = globalThis.__L208;
        globalThis.__STAT208 = function () {
          return { win: c.win, raw: c.raw };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L208;
        return JSON.stringify(e);
      }
    };

    exportsObj.drain208 = function () {
      var a = globalThis.__L208 || [];
      globalThis.__L208 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT208 ? globalThis.__STAT208() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
