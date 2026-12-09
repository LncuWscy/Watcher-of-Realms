# -*- coding: utf-8 -*-
import sys, os, time
sys.path.insert(0, r'D:\Yx\WOR\_tools')
ROOT=r'D:\Yx\WOR'
import frida
msgs=[]
def on_message(msg, data):
    if msg.get('type')=='log':
        msgs.append(msg.get('payload'))
        print('LOG:', msg.get('payload'), flush=True)
    elif msg.get('type')=='error':
        print('ERR:', msg.get('description'), flush=True)
pid=None
try:
    device=frida.get_local_device()
    pid=device.spawn([os.path.join(ROOT,'Watcher of Realms.exe'),'-logFile',os.path.join(ROOT,'_docs','test-early.log')])
    session=device.attach(pid)
    src=open(os.path.join(ROOT,'_tools','ctd_early_guard.js'),encoding='utf-8').read()
    script=session.create_script(src)
    script.on('message', on_message)
    script.load()
    device.resume(pid)
    print('spawned pid',pid,'waiting 20s...',flush=True)
    time.sleep(20)
    try: session.detach()
    except: pass
except Exception as e:
    print('EXC:', repr(e), flush=True)
    try:
        if pid: device.kill(pid)
    except: pass
# 结论
ok=[m for m in msgs if m and 'OK stub installed' in str(m)]
print('\n=== RESULT ===')
print('stub installed:', bool(ok))
print('all logs:', msgs[:20])
