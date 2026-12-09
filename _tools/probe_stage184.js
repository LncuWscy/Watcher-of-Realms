// 阶段184：直接在 tgrpdownloader.dll 里观测 SettingRequester 的真实成败原因
//
// 【当前状态】
//   · 请求 4/4 到达本地 443，服务端 4/4 回 200 + 1325B
//   · 客户端仍 err = -1，msg 恒空，且 4 次重试在 40ms 内打完
//   · 说明失败发生在**响应体解析**（parse settings 抛异常被吞），
//     但 data/settings 结构、全量键值都试过了
//
// 【本探针】
// 直接在 tgrpdownloader.dll 里定位日志点，用 Frida 读实参：
//   "SettingRequester, parse settings ex = %s"   0x1d8921 附近
//   "SettingRequester, get async setting success"
//   "DownloadSetting, request failed, can_retry = %d, err = %d, msg = %s"
//
// 由于该 DLL 是 C++（非 il2cpp），日志走 glog：
//   LOG(ERROR) 宏会拼 fmt 后调 fwrite/WriteFile。
// 更稳的做法：hook Windows 的 WriteFile / WriteConsoleA，
// 把包含 "parse settings ex" / "request failed" 的整行抓出来 ——
// 这样能拿到被 %s 填充的真实异常文本（客户端日志里 msg 是空的，
// 说明 msg 走的是另一条路径，但 parse ex 那行一定带异常内容）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm184 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L184 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L184.push(o); return o;
      };
      var hits = [];
      var seen = {};

      var note = function (s) {
        if (hits.length < 80) {
          hits.push(s);
        }
      };

      // 扫描内存中是否出现关键字符串（写出前的缓冲）
      function scanBuf(p, n) {
        try {
          if (!p || p.isNull() || n <= 0 || n > 65536) return;
          var s = p.readUtf8String(Math.min(n, 4096));
          if (!s) return;
          if (s.indexOf('parse settings') >= 0 ||
              s.indexOf('SettingRequester') >= 0 ||
              s.indexOf('DownloadSetting') >= 0 ||
              s.indexOf('request success') >= 0) {
            note(s.replace(/\u0000+$/, '').slice(0, 400));
          }
        } catch (e) {}
      }

      try {
        // ① WriteFile
        try {
          var pW = Module.getExportByName('kernel32.dll', 'WriteFile');
          Interceptor.attach(pW, {
            onEnter: function (args) {
              try { scanBuf(args[1], args[2].toInt32()); } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'WriteFile' });
        } catch (e) { L({ k: 'arm-fail', n: 'WriteFile', e: '' + e }); }

        // ② fwrite（CRT，glog 常用）
        try {
          var msvcrt = null;
          ['msvcrt.dll', 'ucrtbase.dll'].forEach(function (m) {
            if (!msvcrt) { try { msvcrt = Process.getModuleByName(m); } catch (e) {} }
          });
          if (msvcrt) {
            var pF = msvcrt.getExportByName('fwrite');
            Interceptor.attach(pF, {
              onEnter: function (args) {
                try { scanBuf(args[0], args[2].toInt32() * args[1].toInt32()); } catch (e) {}
              }
            });
            L({ k: 'arm', n: 'fwrite@' + msvcrt.name });
          }
        } catch (e) { L({ k: 'arm-fail', n: 'fwrite', e: '' + e }); }

        // ③ OutputDebugStringA
        try {
          var pO = Module.getExportByName('kernel32.dll', 'OutputDebugStringA');
          Interceptor.attach(pO, {
            onEnter: function (args) {
              try {
                var s = args[0].readUtf8String();
                if (s) note('ODS: ' + s.slice(0, 400));
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'OutputDebugStringA' });
        } catch (e) { L({ k: 'arm-fail', n: 'ODS', e: '' + e }); }

        // ④ 直接 hook SettingRequester 的 parse 失败点（若符号可用）
        var dl = null;
        try { dl = Process.getModuleByName('tgrpdownloader.dll'); } catch (e) {}
        if (dl) {
          L({ k: 'dll', n: dl.name, base: dl.base.toString(), size: dl.size });
        } else {
          L({ k: 'warn', n: 'tgrpdownloader.dll 未加载（可能已被静态链接进主程序）' });
        }

        out.ok = true;
        out.note = 'armed184(解析失败原因捕获)';
        out.log = globalThis.__L184;
        globalThis.__STAT184 = function () {
          return { n: hits.length, hits: hits.slice(0, 40) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L184;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain184 = function () {
      var a = globalThis.__L184 || [];
      globalThis.__L184 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT184 ? globalThis.__STAT184() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
