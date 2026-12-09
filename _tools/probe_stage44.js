// 阶段44：观测所有出站连接的目标（ip:port），确认哪一处能改
//
// 思路（阶段24 第 7 节）：与其修公告崩溃，不如直接在客户端侧把连接目标
// 改成 127.0.0.1:4106。但改之前必须先看清：
//   1) 客户端到底调用几次 ConnectServer、每次目标是什么
//   2) 登录服(4000) 与游戏服(4106) 是否走同一个函数
//
// 签名（script.json 权威）：
//   NetTcpSocket.ConnectServer(NetTcpSocket* this, String* ip, int port, CallBack* cb)
//   → rcx=this, rdx=ip(String*), r8d=port, r9=callback
//
//   LoginTcpSocket.ConnectAsync(LoginTcpSocket* this, String* ip, int port, Socket* s)
//   → 同上布局
//
// 本探针只读，不改任何参数。先看清事实，再决定改哪里。
(function () {
  function apply(exportsObj) {
    exportsObj.arm44 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L44 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L44.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 读 IL2CPP 字符串：StringWrapper / System.String
        // System.String: +0x10 length(int), +0x14 chars(utf16)
        var readStr = function (p) {
          try {
            if (p.isNull()) return null;
            var len = p.add(0x10).readS32();
            if (len <= 0 || len > 256) return null;
            var buf = p.add(0x14).readByteArray(len * 2);
            var u = new Uint16Array(buf);
            var s = '';
            for (var i = 0; i < len; i++) s += String.fromCharCode(u[i]);
            return s;
          } catch (e) { return null; }
        };

        // 1) NetTcpSocket.ConnectServer
        Interceptor.attach(A(0x21FB8D0), {
          onEnter: function (args) {
            try {
              var ip = readStr(args[1]);
              var port = args[2].toInt32();
              // 判断是哪个子类
              var typeName = '?';
              try {
                var thisObj = args[0];
                var klass = thisObj.add(0).readPointer();   // Il2CppObject->klass
                if (!klass.isNull()) {
                  var namePtr = klass.add(0x10).readPointer();  // klass->name
                  typeName = readStr(namePtr) || '?';
                }
              } catch (e) {}
              L({ k: 'ConnectServer', ip: ip, port: port, type: typeName });
            } catch (e) { L({ k: 'cs-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'NetTcpSocket.ConnectServer', rva: '0x21FB8D0' });

        // 2) LoginTcpSocket.ConnectAsync
        Interceptor.attach(A(0xFD4A40), {
          onEnter: function (args) {
            try {
              var ip = readStr(args[1]);
              var port = args[2].toInt32();
              L({ k: 'ConnectAsync', ip: ip, port: port });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'LoginTcpSocket.ConnectAsync', rva: '0xFD4A40' });

        // 3) 对照：底层 socket connect（如果能看到真实的连接动作）
        Interceptor.attach(A(0x21FC130), {
          onEnter: function () { L({ k: 'ConnectCB' }); }
        });
        L({ k: 'arm', n: 'NetTcpSocket.ConnectCB', rva: '0x21FC130' });

        out.ok = true;
        out.note = 'armed44';
        out.log = globalThis.__L44;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L44;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain44 = function () {
      var a = globalThis.__L44 || [];
      globalThis.__L44 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
