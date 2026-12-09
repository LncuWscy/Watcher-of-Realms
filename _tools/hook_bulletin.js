// 阶段5 探针：让公告环节走「无回调」同步分支，观察客户端是否自行发 CheckUpgrade。
// 依据：Handler_Login_GetBuuletin_SC.HandleMessage (RVA 0xFD3660)
//   FD3807  mov rax,[rip+0x483cb22]   ; LoginUtility 类指针
//   FD380E  mov rcx,[rax+0xb8]        ; 静态字段区
//   FD3815  mov rax,[rcx+0x10]        ; OnLoginGetBulletinCS
//   FD3819  test rax,rax / jne 异步分支
//   FD3824  call 0xD3D090             ; 同步分支：LoginCheckUpgradeCS
(function () {
  function apply(exportsObj) {
    exportsObj.arm9 = function (skipBulletin) {
      var out = { ok: false, note: '' };
      globalThis.__SKIP_BULLETIN = !!skipBulletin;
      try {
        globalThis.__L9 = [];
        var ga = Process.getModuleByName('GameAssembly.dll');

        function L(o) {
          (globalThis.__L9 = globalThis.__L9 || []).push(o);
          try { send({ probe: o }); } catch (e) {}   // 实时上报，不依赖轮询
        }

        var hdl = ga.base.add(0xFD3660);   // HandleMessage
        Interceptor.attach(hdl, {
          onEnter: function (args) { L({ ev: 'HandleMessage hit' }); }
        });

        // 更底层的锚点：Cmd_Login_GetBulletin_SC.Unpack (0x2E51430)
        // 只要客户端解了公告包就一定命中，用来判定「包是否被受理」
        Interceptor.attach(ga.base.add(0x2E51430), {
          onEnter: function (args) { L({ ev: 'GetBulletin_SC.Unpack hit' }); }
        });

        // 观察 CheckUpgrade_SC 的解析入口（只挂 Unpack，不做加解密钩子——
        // 实测挂 AESDecrypt 会拖慢客户端并让流程不复现）
        Interceptor.attach(ga.base.add(0x2E4FC50), {
          onEnter: function () { L({ ev: 'CheckUpgrade_SC.Unpack hit' }); }
        });

        // 判定客户端在 Auth 之后是否仍在读取 socket。
        // 模块名实测为 WS2_32.dll（全大写），getExportByName 大小写敏感，
        // 因此改为枚举导出表按名字匹配。
        try {
          var mod = null;
          Process.enumerateModules().forEach(function (m) {
            if (!mod && /^ws2_32\.dll$/i.test(m.name)) mod = m;
          });
          var got = {};
          if (mod) {
            mod.enumerateExports().forEach(function (e) {
              if (/^(recv|WSARecv|recvfrom|WSARecvFrom)$/i.test(e.name)) {
                got[e.name] = e.address;
              }
            });
          }
          var names = Object.keys(got);
          L({ ev: 'ws2 exports', found: names, module: mod ? mod.name : null });
          // 实测 recv 抓到的都是本地文件读（hex 是地址字符串），
          // Unity 的网络走 WSARecv（重叠 I/O），因此改挂 WSARecv。
          // 签名: int WSARecv(SOCKET s, LPWSABUF bufs, DWORD count,
          //                  LPDWORD lpNumberOfBytesRecvd, LPDWORD lpFlags,
          //                  LPWSAOVERLAPPED ov, LPWSAOVERLAPPED_COMPLETION_ROUTINE cb)
          if (got['WSARecv']) {
            try {
              Interceptor.attach(got['WSARecv'], {
                onEnter: function (args) {
                  this.bufs = args[1];
                  this.cnt = args[2].toInt32();
                  this.out = args[3];
                },
                onLeave: function (ret) {
                  var ok = ret.toInt32() === 0;
                  var n = 0;
                  try { if (this.out && !this.out.isNull()) n = this.out.readU32(); } catch (e) {}
                  if (n > 0) {
                    var hex = '', total = 0;
                    try {
                      var take = Math.min(n, 24);
                      var base = this.bufs.readPointer();       // bufs[0].buf
                      var b = new Uint8Array(base.readByteArray(take));
                      for (var i = 0; i < take; i++) {
                        hex += ('0' + b[i].toString(16)).slice(-2) + ' ';
                      }
                      total = this.bufs.add(Process.pointerSize).readU32();  // bufs[0].len
                    } catch (e) { hex = 'readerr ' + e; }
                    L({ ev: 'wsarecv', ok: ok, n: n, buflen: total, hex: hex.trim() });
                  } else if (ret.toInt32() !== 0) {
                    L({ ev: 'wsarecv-pending-or-err', ret: ret.toInt32() });
                  }
                }
              });
              L({ ev: 'WSARecv hook ok', addr: got['WSARecv'].toString() });
            } catch (e) { L({ ev: 'WSARecv hook fail', e: '' + e }); }
          }
        } catch (e) { L({ ev: 'recv hook err', e: '' + e }); }

        // InitGameServer（0xFD16E0）：确认是否真的进入游戏服接管逻辑
        Interceptor.attach(ga.base.add(0xFD16E0), {
          onEnter: function () { L({ ev: 'InitGameServer hit' }); }
        });

        // 绕过公告环节：把 LoginGetBulletinCS 直接换成 LoginCheckUpgradeCS。
        // 依据 LoginUtility：
        //   LoginGetBulletinCS   0xD3CE70  (Action<bool>)
        //   LoginCheckUpgradeCS  0xD3D090  (Action<bool>)
        // 两者签名一致，回调可原样转交。客户端收到 GetBulletin_SC 后常直接丢弃该包，
        // 导致流程永久停在公告；改为主动推进到 CheckUpgrade。
        if (globalThis.__SKIP_BULLETIN) {
          var checkUpgrade = new NativeFunction(ga.base.add(0xD3D090), 'void', ['pointer']);
          Interceptor.replace(ga.base.add(0xD3CE70),
            new NativeCallback(function (cb) {
              L({ ev: 'LoginGetBulletinCS -> LoginCheckUpgradeCS' });
              checkUpgrade(cb);
            }, 'void', ['pointer']));
          L({ ev: 'bulletin bypass installed' });
        }

        Interceptor.attach(hdl, {
          onEnter: function (args) {
            try {
              // [rip+0x483cb22] 相对指令后一条；指令在 0xFD3807，长 7 字节
              var ripNext = ga.base.add(0xFD3807 + 7 + 0x483cb22);
              var cls = ripNext.readPointer();
              if (cls.isNull()) { L({ ev: 'cls null' }); return; }
              var statics = cls.add(0xb8).readPointer();
              if (statics.isNull()) { L({ ev: 'statics null' }); return; }
              var slot = statics.add(0x10);
              var before = slot.readPointer();
              L({ ev: 'pre', cb: before.toString() });
              if (!before.isNull()) {
                slot.writePointer(ptr('0x0'));   // 清空回调 -> 走同步推进分支
                L({ ev: 'cleared' });
              }
            } catch (e) { L({ ev: 'err', e: '' + e }); }
          }
        });

        // 观察 CheckUpgrade 发送点（LoginCheckUpgradeCS）
        Interceptor.attach(ga.base.add(0xD3D090), {
          onEnter: function () { L({ ev: 'CheckUpgradeCS called' }); }
        });

        out.ok = true;
        out.note = 'armed9';
        out.log = globalThis.__L9 || [];   // 挂载阶段的事件直接随返回值回传
        return JSON.stringify(out);
      } catch (e) { out.note = 'EXC ' + e; return JSON.stringify(out); }
    };

    exportsObj.dump9 = function () {
      return JSON.stringify({ log: globalThis.__L9 || [] });
    };

    exportsObj.clear9 = function () {
      globalThis.__L9 = [];
      return JSON.stringify({ ok: true });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
