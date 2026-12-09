// 在收到 GetBulletin_CS 后，抓一次全线程栈，判定客户端在等什么。
(function () {
  function apply(exportsObj) {
    exportsObj.stacks = function () {
      try {
        var out = [];
        Process.enumerateThreads().forEach(function (t) {
          var bt = [];
          try {
            bt = Thread.backtrace(t.context, Backtracer.ACCURATE)
              .slice(0, 8)
              .map(function (a) {
                var m = Process.findModuleByAddress(a);
                var sym = null;
                try { sym = DebugSymbol.fromAddress(a); } catch (e) {}
                var name = m ? m.name : '?';
                var off = m ? a.sub(m.base) : a;
                return name + '+0x' + off.toString(16) +
                       (sym && sym.name ? ' ' + sym.name : '');
              });
          } catch (e) { bt = ['bt-error ' + e]; }
          out.push({ tid: t.id, name: t.name || '', bt: bt });
        });
        return JSON.stringify({ n: out.length, threads: out });
      } catch (e) { return JSON.stringify({ err: '' + e }); }
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
