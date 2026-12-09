// 阶段188：直接抓 Cronet 的请求回调 —— 看清 err=-1 的真实来源
//
// 【已排除的全部假设】
//   ✗ 域名解析（hosts 已重定向，服务端 4/4 收到请求）
//   ✗ TLS 握手（客户端能读到完整响应头：Server/Date/Content-Type/Content-Length）
//   ✗ HTTP 传输（服务端 sendall 成功、已发 FIN、手工直连可完整读回 1311B）
//   ✗ 代理干扰（把 *.bytegsdk.com 加进 ProxyOverride 后行为不变）
//   ✗ JSON 结构（data/settings 两种形态都试过；连 "parse settings ex" 都没打出来）
//   ✗ 连接保持（阶段186 的死等 bug 已修，仍 err=-1）
//
// 【结论】失败发生在 Cronet 的 URLRequest 回调层，而不是 HTTP 语义层。
// DLL 字符串实证（tgrpdownloader.dll）：
//   "ResponseStarted, http_status_code =  %d, http_status_text = %s "
//   "OnSucceeded called."          OnFailed called: %s
//   "OnCanceled called."           cancel
//   "Cronet_UrlResponseInfo_http_status_code_get"
//   "Cronet_UrlRequestParams_upload_data_provider_set"
//   以及 Cronet_UrlRequestStartWithParams 等 C API。
//
// 本探针 hook Cronet 的三个 C API 回调入口，抓 callback 对象与 err_code：
//   Cronet_UrlRequestCallback_OnSucceeded
//   Cronet_UrlRequestCallback_OnFailed
//   Cronet_UrlRequestCallback_OnResponseStarted
// 这些符号在 tgrpdownloader.dll 的导出表里（若为静态链接则在 GameAssembly 里）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm188 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L188 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L188.push(o); return o;
      };

      var c = { ok: 0, fail: 0, started: 0, cancel: 0 };
      var reqIds = [];

      function tryHook(modName, symName, tag, onEnterFn) {
        var mod = null;
        try { mod = Process.getModuleByName(modName); } catch (e) { return false; }
        var p = null;
        try { p = mod.getExportByName(symName); } catch (e) { return false; }
        if (!p) return false;
        try {
          Interceptor.attach(p, { onEnter: onEnterFn });
          L({ k: 'arm', n: tag + '@' + modName + '!' + symName });
          return true;
        } catch (e) {
          L({ k: 'arm-fail', n: tag, e: '' + e });
          return false;
        }
      }

      var mods = ['tgrpdownloader.dll', 'GameAssembly.dll'];

      var onOk = function (args) {
        c.ok++;
        if (c.ok <= 6) L({ k: 'CRONET-SUCCEEDED', n: c.ok });
      };
      var onFail = function (args) {
        c.fail++;
        var code = -999;
        try { code = args[2].toInt32(); } catch (e) {}
        if (c.fail <= 10) L({ k: 'CRONET-FAILED', n: c.fail, err_code: code });
      };
      var onStarted = function (args) {
        c.started++;
        if (c.started <= 6) L({ k: 'CRONET-STARTED', n: c.started });
      };
      var onCancel = function (args) {
        c.cancel++;
        if (c.cancel <= 6) L({ k: 'CRONET-CANCEL', n: c.cancel });
      };

      var any = false;
      for (var i = 0; i < mods.length; i++) {
        any = tryHook(mods[i], 'Cronet_UrlRequestCallback_OnSucceeded', 'ON-OK',
                      onOk) || any;
        any = tryHook(mods[i], 'Cronet_UrlRequestCallback_OnFailed', 'ON-FAIL',
                      onFail) || any;
        any = tryHook(mods[i], 'Cronet_UrlRequestCallback_OnResponseStarted', 'ON-START',
                      onStarted) || any;
        any = tryHook(mods[i], 'Cronet_UrlRequestCallback_OnCanceled', 'ON-CANCEL',
                      onCancel) || any;
      }

      if (!any) {
        // 兜底：扫导出表里所有含 Cronet 的符号
        for (var j = 0; j < mods.length; j++) {
          var m = null;
          try { m = Process.getModuleByName(mods[j]); } catch (e) { continue; }
          try {
            var exps = m.enumerateExports();
            var found = [];
            for (var k = 0; k < exps.length && found.length < 40; k++) {
              if (/cronet/i.test(exps[k].name)) found.push(exps[k].name);
            }
            L({ k: 'exports', n: m.name, cronet: found.slice(0, 40) });
          } catch (e) {}
        }
      }

      out.ok = true;
      out.note = 'armed188(Cronet 回调) hooked=' + (any ? 'yes' : 'no');
      out.log = globalThis.__L188;
      globalThis.__STAT188 = function () {
        return { ok: c.ok, fail: c.fail, started: c.started, cancel: c.cancel };
      };
      return JSON.stringify(out);
    };

    exportsObj.drain188 = function () {
      var a = globalThis.__L188 || [];
      globalThis.__L188 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT188 ? globalThis.__STAT188() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
