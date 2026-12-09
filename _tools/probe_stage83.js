// 阶段83：给 wor_rpc.js 增加 stacks() 方法，抓客户端全线程栈
//
// 目的：定位 SBeg=7 修复后，客户端收到 Bulletin 响应但 GetBulletin_SC.Unpack
// 零命中的原因（客户端卡在哪一层）。
//
// stacks() 返回所有线程的 tid、name、栈回溯（含模块名+偏移）。
(function () {
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    rpc.exports.stacks = function () {
      try {
        var threads = Process.enumerateThreads();
        var out = [];
        for (var i = 0; i < threads.length; i++) {
          var t = threads[i];
          var rec = { tid: t.id };
          try {
            // 线程名
            rec.name = '?';
          } catch (e) {}
          try {
            var ctx = t.context;
            var bt = Thread.backtrace(ctx, Backtracer.FUZZY).slice(0, 24);
            rec.bt = bt.map(function (f) {
              try {
                var m = Process.findModuleByAddress(f);
                if (m) return m.name + '+0x' + f.sub(m.base).toInt32().toString(16);
                return f.toString();
              } catch (e) { return '?'; }
            });
          } catch (e) {
            rec.bt = ['backtrace-fail: ' + e];
          }
          out.push(rec);
        }
        return JSON.stringify({ threads: out });
      } catch (e) {
        return JSON.stringify({ err: '' + e });
      }
    };
  }
})();
