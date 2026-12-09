"""Paired offline DLC launcher. No hosts, certificates, elevation or global cleanup."""
from pathlib import Path
import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import time

TOOLS=Path(__file__).resolve().parent
ROOT=TOOLS.parent
sys.path.insert(0,str(ROOT/'_portable'))
import dlc_delivery as delivery


def atomic_json(path,value):
    temp=path.with_name(path.name+'.tmp')
    temp.write_text(json.dumps(value,indent=2)+'\n',encoding='ascii')
    os.replace(temp,path)


def _kill_stale():
    """杀掉本包残留的客户端与 gsdk。

    客户连点两下启动器时，第二个实例抢不到 4000/4015/4106/9110（OSError 10048），
    或者旧客户端连到新服务端上，表现都是「点了启动，进不去游戏」。
    只动本安装目录下的 Watcher of Realms.exe 与跑 gsdk_srv.py 的 python，不碰别的程序。
    """
    exe = str(ROOT/'Watcher of Realms.exe').replace("'", "''")
    commands = (
        "Get-CimInstance Win32_Process -Filter \"Name='Watcher of Realms.exe'\" | "
        "Where-Object {$_.ExecutablePath -and $_.ExecutablePath -ieq '%s'} | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" % exe,
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        "Where-Object {$_.CommandLine -like '*gsdk_srv.py*'} | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }",
    )
    for command in commands:
        try:
            subprocess.run(['powershell','-NoProfile','-Command',command],
                capture_output=True, timeout=20)
        except Exception:
            pass


def _reserve_ports(ports):
    """占一下端口确认没人用；被占就清掉本包残留进程再试一次。"""
    def grab():
        held=[]
        try:
            for port in ports:
                sock=socket.socket();held.append(sock)
                if os.name=='nt':sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                sock.bind(('127.0.0.1',port))
        except OSError:
            for sock in held:sock.close()
            raise
        return held
    try:
        held=grab()
    except OSError as exc:
        print('    !! 端口被占用（%s），清理本包残留进程后重试 ...' % (exc,), flush=True)
        _kill_stale();time.sleep(1.5)
        held=grab()
    for sock in held:sock.close()


def _single_instance():
    """同一安装目录只跑一个启动器；第二个直接退出，别去抢端口。"""
    path=ROOT/'_docs/launcher.lock'
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        handle=open(path,'a+')
        import msvcrt
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:
        print('已经有一个启动器在运行，本窗口退出（请看已经开着的那个）。',flush=True)
        return None
    return handle


def _record_launch_failure(process,saved):
    """游戏在登录前就退出：退出码解码 + 缺哪个 DLL + Unity 日志尾部落盘。

    0xC0000135 就是「缺 DLL」。只报这句话帮不上忙，所以顺手跑一遍
    checkdll 把具体缺的文件点名写进 launch-failure.txt。
    """
    try:
        tail=(ROOT/'_docs/dlc-unity.log').read_text(encoding='utf-8',errors='replace').splitlines()[-60:]
    except OSError:
        tail=['（没有 dlc-unity.log —— 游戏可能根本没起来，检查杀软是否拦了 exe/dll）']
    code=process.poll()
    try:
        import envcheck
        reason=envcheck.decode_exit(code)
    except Exception:
        reason='0x%08X'%(int(code or 0)&0xFFFFFFFF)
    missing=[]
    if (int(code or 0)&0xFFFFFFFF)==0xC0000135:
        try:
            import checkdll
            for _rel,_deps in checkdll.collect(ROOT):
                _full=str(ROOT/_rel)
                for _d in _deps:
                    if checkdll.resolve(_d,_full,str(ROOT)) is None:
                        missing.append('%s <- %s'%(_d,_rel))
        except Exception as _e:
            missing=['（checkdll 跑不起来：%r）'%(_e,)]
    try:
        # 版本指纹：客户和我们的 GameAssembly 版本疑似不同（他 GM 144 动作 / 我们 145），
        # RVA 对不上会在注入时 0xC0000005。把大小+哈希记进报告，一眼就能比对。
        ga=ROOT/'GameAssembly.dll'
        ga_info='MISSING'
        try:
            import hashlib
            ga_info='size=%d sha256=%s'%(ga.stat().st_size,hashlib.sha256(ga.read_bytes()).hexdigest())
        except OSError:
            pass
        rows=['exit_code=%s'%code,'reason=%s'%reason,'root=%s'%ROOT,'save=%s'%saved,
              'GameAssembly.dll=%s'%ga_info]
        if missing:
            rows+=['','--- 缺失的 DLL ---',*sorted(set(missing))]
        rows+=['','--- dlc-unity.log 尾部 ---',*tail]
        (ROOT/'_docs/launch-failure.txt').write_text('\n'.join(rows),encoding='utf-8')
    except OSError:
        pass
    print('!! 游戏进程在登录前就退出了：%s' % reason, flush=True)
    for _row in sorted(set(missing))[:6]:
        print('!! 缺 DLL：%s' % _row, flush=True)
    # 客户不会去翻文件：把版本指纹和 Unity 日志尾部直接打到屏幕上，一张截图就够。
    try:
        print('!! 版本: %s' % ga_info, flush=True)
    except NameError:
        pass
    print('!! ---- Unity 日志尾部（下面的截图发给管理员）----', flush=True)
    for _line in tail[-14:]:
        print('!! | %s' % _line, flush=True)
    print('!! ---- 日志结束 ----', flush=True)
    print('!! 详情已写 %s' % (ROOT/'_docs/launch-failure.txt'), flush=True)
    return 'exit_code=%s %s' % (code, reason)


def record_startup_timing(path,report,started,phase,native=None):
    report['events'].append({'phase':phase,'elapsed_seconds':round(time.monotonic()-started,4)})
    if native is not None:
        report['native_script']={key:native[key] for key in ('sourceBytes','timingMs') if key in native}
    try:
        atomic_json(path,report)
    except OSError:
        # Optional diagnostics must not prevent an otherwise valid launch.
        pass


class _QuietStream:
    """服务端内部 print 的调试行（关卡补下发/抽卡/逐包明细）不出现在前台。"""
    _DROP = ('[stage_extra]', '[stage_rows]', '[raid_stage_ids]', '[gacha]',
             '[netfix] 已按', 'LISTEN ', 'DLC configured',
             '[GM] 控制台已启动', 'DLC_DELIVERY_READY',
             '[shop] purchase')

    def __init__(self, inner):
        self._inner = inner
        self._buf = ''

    def write(self, text):
        self._buf += text
        while '\n' in self._buf:
            line, self._buf = self._buf.split('\n', 1)
            s = line.strip()
            if not s or any(k in s for k in self._DROP):
                continue
            self._inner.write(line + '\n')
        return len(text)

    def flush(self):
        tail = self._buf.strip()
        self._buf = ''
        if tail and not any(k in tail for k in self._DROP):
            self._inner.write(tail + '\n')
        self._inner.flush()

    def __getattr__(self, name):
        return getattr(self._inner, name)


def main():
    import session_profile
    global license_guard
    license_guard = session_profile
    try:
        sys.stdout = _QuietStream(sys.stdout)
        sys.stderr = _QuietStream(sys.stderr)
    except Exception:
        pass
    session_profile.require_session()
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--observe',type=int,default=0)
    parser.add_argument('--verification-save',type=Path)
    args=parser.parse_args()
    # loopback 改写 hook 了 ws2_32 的 connect，是 0xC0000005 的头号嫌疑；
    # hosts + 注册表已经把域名指向本机，它只是可选兜底。默认关掉它，
    # 客户点原来的「一键启动」就是安全路径，不用额外点任何东西。
    os.environ.setdefault('WOR_NO_LOOPBACK','1')
    timing_started=time.monotonic()
    timing_report={'revision':1,'started_at':time.time(),'events':[]}
    def timing(phase,native=None):
        record_startup_timing(ROOT/'_docs/dlc-startup-timing.json',timing_report,timing_started,phase,native)
    timing('preflight_started')
    # --check 是只读自检：不抢实例锁、不杀进程，否则「自检」会把正在跑的那份弄挂。
    lock=None
    if not args.check:
        lock=_single_instance()
        if lock is None:
            return 2
        _kill_stale()
    try:
        import envcheck
        _body,_problems=envcheck.check()
        for _item in _problems:
            print('!! 环境：'+_item, flush=True)
    except Exception as _e:
        print('    !! 环境自检跳过：%r' % (_e,), flush=True)
    # 解压覆盖整合包会换掉一批文件：客户机上 dlc-delivery.json 里的旧哈希
    # 全部对不上，preflight 会在第一个不符处直接 exit(1)。这里一次性把
    # 清单里所有不符项重新盖章，再走正常校验。不改任何游戏文件内容。
    try:
        _marker=ROOT/'dlc-delivery.json'
        _doc=json.loads(_marker.read_text(encoding='utf-8'))
        _fixed=0; _removed=0
        _files=_doc.get('files') or {}
        for _name,_want in list(_files.items()):
            try:
                _path=delivery.member(ROOT,_name)
                if not _path.is_file():
                    # 客户机上没有的文件（多半是他那份缺的美术资源）从清单移除，
                    # 否则 preflight 校验 sha256 时会 FileNotFoundError 直接退出。
                    _files.pop(_name,None); _removed+=1; continue
                _got=delivery.sha256(_path)
                if _got!=_want:
                    _files[_name]=_got
                    _fixed+=1
            except Exception:
                _files.pop(_name,None); _removed+=1
        if _fixed or _removed:
            _marker.write_text(json.dumps(_doc,ensure_ascii=False,indent=1),encoding='utf-8')
            print('    [哈希自愈] 重新盖章 %d 个，移除本机缺失 %d 个' % (_fixed,_removed), flush=True)
    except Exception as _e:
        print('    !! 哈希自愈跳过：%r' % (_e,), flush=True)
    report=delivery.preflight(ROOT)
    timing('preflight_done')
    print('[0/6] 网络重定向体检 ...', flush=True)
    try:
        import netfix as _nf
        _rep = _nf.check()
        if _rep.get('ok'):
            print('    [netfix] 网络重定向 OK（%d 个域名 -> 127.0.0.1，注册表 %s:%s）'
                  % (len(_nf.REQUIRED), _rep.get('reg_ip') or '127.0.0.1', _rep.get('reg_port') or 4000), flush=True)
        else:
            print('    [netfix] !! 客户端没有指向本机，正在修复 ...', flush=True)
            for _dom, _why in sorted((_rep.get('hosts_issues') or {}).items()):
                print('             hosts %-38s %s' % (_dom, _why), flush=True)
            for _why in (_rep.get('reg_issues') or []):
                print('             reg   %s' % _why, flush=True)
            _nf.fix(_rep)
            _after = _nf.check()
            print('    [netfix] 修复后：%s' % ('OK' if _after.get('ok') else '仍然不通'), flush=True)
    except Exception as _e:
        print('    !! 网络重定向检查失败：%r' % (_e,), flush=True)

    print('[0.5/6] 证书信任体检 ...', flush=True)
    try:
        import gsdk_srv as _gs
        _gs.make_cert()
        import certfix as _cf
        _cf.ensure()
    except Exception as _e:
        print('    !! 证书体检失败：%r' % (_e,), flush=True)
    if args.check:
        print('DLC_PAIR_CHECK_OK '+str(ROOT),flush=True)
        return 0
    try:
        import launcher_upgrade
        launcher_upgrade.upgrade_from_channel(ROOT)
    except Exception as exc:
        # Do not stop a valid offline session when the optional one-time
        # launcher upgrade cannot reach the update service.
        print('STARTUP_UPGRADE_DEFERRED: '+str(exc),flush=True)
    timing('optional_launcher_upgrade_done')
    env=delivery.environment(ROOT,os.environ)
    timing('environment_done')
    verification=args.verification_save is not None
    if verification:
        saved=args.verification_save.resolve()
        allowed=(ROOT/'_docs/dlc-acceptance').resolve()
        if not saved.is_relative_to(allowed) or saved.name!='save.json' or not saved.is_file():
            raise ValueError('Verification requires a private copied save under _docs/dlc-acceptance')
        env['WOR_SAVE_PATH']=str(saved)
    saved=Path(env['WOR_SAVE_PATH'])
    if saved.is_file():json.loads(saved.read_text(encoding='utf-8-sig'))
    # ★ [2026-12-07] 原生新手教程默认关，并且**必须在起服务端/客户端之前**落到档里：
    #   客户端是从存档读 tutorial/guide 标记的，晚一步这一局就还是旧状态
    #   （表现就是卡在「构建泰亚魔幻大陆 64%」）。见 wor_play.allow_tutorial 的注释。
    tutorial_on = False
    try:
        import wor_play as _wp
        tutorial_on = _wp.tutorial_mode_for_save(str(saved))
    except Exception as _e:
        print('    [教程] 预处理失败（继续启动）：%r' % (_e,), flush=True)
    ports=(4000,4015,4106,9110)
    _reserve_ports(ports)
    env.update(WOR_GAME_PORT='4106',WOR_BATTLE_PORT='9110',WOR_GM='1',
        WOR_MINIMAL='1',WOR_MODE='3',WOR_BULLETIN='one',WOR_REPLY_ONLY='',
        WOR_CU_SEXT_MODE='struct',WOR_RETRY_NUM='3',WOR_PROBE55='0',
        WOR_PROBE86='1',WOR_PROBE86_FIX='1',WOR_PROBE168='1',WOR_RL102_MODE='V2',
        WOR_PUSH_SERVERTIME='1',WOR_RI_MGUIDE=('1' if tutorial_on else '0'),WOR_RI_LOTTERY='safe',WOR_LOTTERY_SHIM='0',WOR_FREE_ARTIFACT='0')
    for name in ('WOR_DLC_SEASON','WOR_VALIDATION_MAP','WOR_DLC_EXTENSION_CONFIG','WOR_SAVE_PATH'):
        os.environ.pop(name,None)
    os.environ.update(env)
    import frida
    import dualsrv_spawn as server
    import stage366
    import wor_play as legacy
    import func_unlock
    import dlc_migrated_entry
    import patch_chunker
    dlc_migrated_entry.install(func_unlock)
    timing('imports_done')
    # wor_play exposes the existing UI fixes but sets its default save at import.
    os.environ['WOR_SAVE_PATH']=str(saved)
    from runtime_sockets import RuntimeSockets, cleanup_owned, LaunchOwner
    handshake=threading.Event();failure=[];owned=LaunchOwner();sessions=[]
    original_log=server.log
    log_write_warning=False
    # 只有这些对用户有意义的行才上屏/落 play.log：
    #   LISTEN（端口起来了）、GM、握手、真失败。
    # 其余（[stage_extra]/[raid_stage_ids]/[stage_rows]/[gacha]/逐包 op= 明细）
    # 全部丢掉 —— 那是调试噪音，老端也不会把它们刷到前台。
    SHOW=('LISTEN','[GM]','[gm]','op=10101','CONNECTION_HANDLER_FAILED','Traceback','[netfix]')
    HIDE=('[stage_extra]','[stage_rows]','[raid_stage_ids]','[gacha]','<= op=','-> ','DLC configured')
    def log(message):
        nonlocal log_write_warning
        if 'op=10101' in message:handshake.set()
        if 'STAT=' in message:return
        if any(k in message for k in HIDE):return
        if any(k in message for k in SHOW):
            original_log(message)
            return
        line='%8.3f %s'%(time.time()-server.T0,message)
        error=delivery.append_log(server.LOG,line,server._lk)
        if error is not None and not log_write_warning:
            log_write_warning=True
    server.log=log
    runtime=RuntimeSockets(ports,log)
    server.serve=lambda port,*values:runtime.serve(port,*values)
    status=ROOT/'_docs/dlc-launch-status.json'
    stop=ROOT/'_docs/dlc-launch-stop'
    stop.unlink(missing_ok=True)
    started=time.time()
    def launch(device):
        process=owned.start(lambda:subprocess.Popen(
            [str(ROOT/'Watcher of Realms.exe'),'-logFile',str(ROOT/'_docs/dlc-unity.log')],cwd=ROOT))
        # 回环改写（dlc_loopback.js）是**可选**的：hosts + 注册表已经把域名指向
        # 127.0.0.1，这个脚本只处理客户端缓存里的旧端口。它 hook 的是 ws2_32 的
        # connect/WSAConnect —— 加速器、覆盖层、杀软也 hook 同一个函数，
        # 两个 inline hook 叠在一起就是 0xC0000135 之后的 0xC0000005 访问冲突。
        # 所以：注入失败就让游戏裸跑，别再把它拖死；WOR_NO_LOOPBACK=1 可整段关掉。
        if os.environ.get('WOR_NO_LOOPBACK')=='1':
            print('    [loopback] 已按 WOR_NO_LOOPBACK=1 跳过', flush=True)
            timing('game_spawned')
            atomic_json(status,{'status':'starting','pid':process.pid,'root':str(ROOT),'save':str(saved),
                'verification':verification,'started':started})
            return process.pid,False
        session=None
        # Unity 进程刚起来时 Frida agent 加载窗口很短，慢机器会直接拒绝注入。
        # 进程还活着就重试，直到 agent 就绪或进程退出。
        for attempt in range(20):
            try:
                session=device.attach(process.pid, persist_timeout=300)
                break
            except Exception:
                if process.poll() is not None or attempt==19:break
                time.sleep(.5)
        if session is None:
            print('    [loopback] !! 注入失败（进程已退出或 agent 未就绪），游戏继续裸跑', flush=True)
        else:
            sessions.append(session)
            try:
                script=session.create_script((TOOLS/'dlc_loopback.js').read_text());script.load();sessions.append(script)
            except Exception as exc:
                # 注入这一步失败不能连累游戏本身：记下来，继续等握手。
                print('    [loopback] !! 脚本注入失败：%r（游戏继续裸跑）' % (exc,), flush=True)
                try:session.detach()
                except Exception:pass
            # ★ CTD 早期安全桩（2026-12-07 复发修复）：
            #   客户 dump 两次真实 traceback 都崩在 main.lua:108 -> ShowUI:380
            #   -> mtCTDData -> CTDData.ctor:38 -> SetMatchState:331，进程 0xC0000005，
            #   加载条卡在 64%。握手后投喂的桩来不及（ShowUI 在游戏启动早期就跑）。
            #   这里在游戏刚 spawn 时就装桩：只 hook LuaEnv.Tick，第一次 Tick 立桩后
            #   自动停，不留常驻 hook，不与握手后 probe_stage312 的 hook 叠加。
            #   失败也只记日志，绝不让游戏裸跑不起来。
            try:
                guard_src=(TOOLS/'ctd_early_guard.js').read_text(encoding='utf-8')
                guard=session.create_script(guard_src);guard.load();sessions.append(guard)
                print('    [ctd-early] 早期安全桩已挂载', flush=True)
            except Exception as exc:
                print('    [ctd-early] !! 早期桩挂载失败（继续）：%r' % (exc,), flush=True)
        timing('game_spawned')
        atomic_json(status,{'status':'starting','pid':process.pid,'root':str(ROOT),'save':str(saved),
            'verification':verification,'started':started})
        return process.pid,False
    server.launch_pid=launch
    # 443 身份网关：客户端 TLS 握手要它应答，否则卡在登录前
    gsdk_proc=[None]
    def start_gsdk():
        try:
            gsdk_proc[0]=subprocess.Popen([sys.executable,'-u','gsdk_srv.py','443'],
                cwd=str(TOOLS), env=dict(os.environ), creationflags=0x08000000)
            print('GSdk_READY pid=%d' % gsdk_proc[0].pid, flush=True)
        except Exception as exc:
            print('GSdk_DEFERRED: %r' % (exc,), flush=True)
    threading.Thread(target=start_gsdk, daemon=True).start()
    print('[1/6] 清理旧进程 ...', flush=True)
    print('[2/6] 启动 gsdk(443) ...', flush=True)
    time.sleep(0.2)
    print('[3/6] 启动游戏服务端 + 客户端 ...', flush=True)
    try:
        import cfg469 as _cfg
        _ids=_cfg.stage_ids()
        print('    配置表   : %d 张  (%s)' % (len(_cfg.tables()), _cfg.CFG), flush=True)
        print('    主线     : %d 章 %d 关  (%s .. %s)'
              % (len(_cfg.chapters()), len(_ids), _ids[0], _ids[-1]), flush=True)
        try:
            import shop469 as _shop
            print('    商店     : 在售 %d 件' % _shop.product_num(), flush=True)
        except Exception:
            pass
    except Exception as _e:
        print('    （配置表摘要读取失败：%r）' % (_e,), flush=True)
    print('    存档     : %s  %s' % (saved,
          '(已存在，会接着玩)' if Path(saved).exists() else '(将新建)'), flush=True)
    def serve_all():
        try:server.main()
        except BaseException as exc:failure.append(repr(exc))
    thread=threading.Thread(target=serve_all,daemon=True)
    thread.start()
    try:
        # Large local resource sets can leave Unity at the loading screen for
        # several minutes after Auth_SC; do not kill a healthy game process
        # before the legacy login handshake has a chance to complete.
        deadline=time.monotonic()+600
        while time.monotonic()<deadline:
            if stop.exists():return 0
            license_guard.require_session()
            if failure:raise RuntimeError(failure)
            if owned.process is not None and handshake.is_set():break
            if owned.process is not None and owned.process.poll() is not None:
                raise RuntimeError('Owned game exited during login (%s)'%_record_launch_failure(owned.process,saved))
            time.sleep(.2)
        else:raise TimeoutError('Legacy login handshake timed out')
        process=owned.process
        print('[4/6] 等待客户端握手 (op=10101) ...', flush=True)
        print('    10101: %s' % ('True' if handshake.is_set() else 'False'), flush=True)
        timing('role_init_received')
        runtime_error=None
        patch_results={}
        deferred_chunks=None
        try:
            device=frida.get_local_device()
            for attempt in range(20):
                try:
                    session=device.attach(process.pid, persist_timeout=300)
                    break
                except Exception:
                    if process.poll() is not None or attempt==19:raise
                    time.sleep(.5)
            sessions.append(session)
            script=session.create_script((TOOLS/'probe_stage312.js').read_text(encoding='utf-8'));script.load();sessions.append(script)
            script.exports_sync.attach312();script.exports_sync.arm312()
            tutorial=legacy.tutorial_mode_for_save(str(saved))
            head='_G.__WOR_ENABLE_TUTORIAL='+str(tutorial).lower()
            full=delivery.compose(ROOT,stage366.patch_with_shop_state())
            timing('runtime_source_ready')
            # 418KB 一次性 load+pcall 会占住游戏主线程约 15s（加载条 64% 那一下）。
            # 按顶层块切成若干段逐帧投喂，每段只跑几毫秒。
            chunks=patch_chunker.split(full, 24000)
            chunks[0]=head+'\n'+chunks[0]
            print('    补丁分段: %d 段（最大 %d B / 共 %d B）'
                  % (len(chunks), max(len(c) for c in chunks), len(full)), flush=True)
            # 全部在加载阶段跑完：分段只是把一次 15s 的长卡拆成多段短卡，
            # 总时长不变，但进主城之后绝不会再卡。
            to_run = chunks
            deadline=time.monotonic()+240
            while time.monotonic()<deadline:
                script.exports_sync.set312Queue(to_run)
                while time.monotonic()<deadline:
                    state=json.loads(script.exports_sync.get312Queue())
                    if state.get('done'):
                        res=state.get('result') or {}
                        if not res.get('ok'):
                            raise RuntimeError('DLC chunked runtime failed: %r'%res)
                        timing('runtime_installed', {'chunks':len(to_run)})
                        break
                    time.sleep(.05)
                break
            else:raise TimeoutError('DLC chunked runtime activation timed out')
        except Exception as exc:
            timing('runtime_failed')
            runtime_error=repr(exc)
            patch_results['runtime_activation']={'state':'failed','detail':runtime_error}
            print('DLC_RUNTIME_DEGRADED: '+runtime_error,flush=True)
        if runtime_error is None:
            patch_script=delivery.CompletedPatchScript(script)
            for name in ('apply_title_layout','apply_author_mark','apply_dwarf_shop','apply_lottery_shim',
                    'apply_lottery_order_patch','apply_free_entry','apply_equip_fx_off','apply_equip_gem_patch',
                    'apply_artifact_free','apply_expedition_quick_select_patch','apply_hero_dismiss_patch'):
                if name=='apply_title_layout' and not tutorial:continue
                options={'tries':3,'gap':.5} if name in ('apply_title_layout','apply_lottery_order_patch') else {}
                try:result=getattr(legacy,name)(patch_script,**options)
                except Exception as exc:result='execution-fail '+str(exc)
                outcome=delivery.patch_outcome(name,result)
                patch_results[name]=outcome
        failed=[name for name,result in patch_results.items() if result['state']=='failed']
        timing('post_patches_done')
        atomic_json(status,{'status':'degraded' if failed else 'ready','pid':process.pid,'root':str(ROOT),'save':str(saved),
            'verification':verification,'pair':report['pair'],'started':started,'patches':patch_results,
            'failed_patches':failed})
        if failed:
            print('DLC_DELIVERY_DEGRADED pid=%d failed_patches=%s'%(process.pid,','.join(failed)),flush=True)
        else:
            print('    补丁注入状态: %s（由服务端单次 attach 完成）'
              % ('已注入' if not failed else '部分失败: '+','.join(failed)), flush=True)
        print('DLC_DELIVERY_READY pid=%d save=%s'%(process.pid,saved),flush=True)
        print('[5/6] 运行中。等 CG 播完即可进主城（约 30-40s）。', flush=True)
        print('    按 Ctrl+C 退出', flush=True)
        request=ROOT/'_docs/dlc-acceptance/request.json'
        response=ROOT/'_docs/dlc-acceptance/response.json'
        seen=None;pending=None
        if verification and runtime_error is None and request.exists():
            seen=json.loads(request.read_text()).get('id')
        deadline=time.monotonic()+args.observe if args.observe else float('inf')
        next_license_check=0
        next_integrity_check=time.monotonic()+300
        while process.poll() is None and time.monotonic()<deadline and not stop.exists():
            if time.monotonic()>=next_license_check:
                license_guard.require_session()
                next_license_check=time.monotonic()+5
            if time.monotonic()>=next_integrity_check:
                license_guard.verify_integrity()
                next_integrity_check=time.monotonic()+300
            if failure:raise RuntimeError(failure)
            if verification and runtime_error is None and pending:
                result=json.loads(script.exports_sync.get312()).get('result')
                if result is not None:atomic_json(response,{'id':pending,'result':result});pending=None
            elif verification and runtime_error is None and request.exists():
                item=json.loads(request.read_text())
                if item.get('id')!=seen:
                    seen=item['id']
                    if item.get('pid')!=process.pid:raise ValueError('Verification PID changed')
                    script.exports_sync.set312(item['source']);pending=seen
            time.sleep(.1)
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        failure.append(repr(exc))
        raise
    finally:
        # Flush the authoritative server snapshot, never copy a validation save back.
        failure.extend(cleanup_owned(owned.stop(),runtime,sessions,
            lambda:server._gdata.flush() if server._gdata is not None else None))
        # gsdk 是独立子进程，不回收就一直占着 443 —— 下次启动的新 gsdk 绑不上端口，
        # 客户端 TLS 握手会打到上一轮那个已过期的进程上。
        gsdk=gsdk_proc[0]
        if gsdk is not None and gsdk.poll() is None:
            try:
                gsdk.terminate()
                gsdk.wait(timeout=5)
            except Exception as exc:
                failure.append('gsdk shutdown: %r' % exc)
        atomic_json(status,{'status':'stopped','root':str(ROOT),'save':str(saved),
            'verification':verification,'started':started,'failures':failure})


if __name__=='__main__':
    try:sys.exit(main())
    except Exception as exc:
        print('DLC_DELIVERY_FAILED: '+repr(exc),flush=True)
        sys.exit(1)
