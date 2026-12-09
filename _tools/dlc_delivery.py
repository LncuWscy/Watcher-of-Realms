"""Read-only paired-runtime preflight shared by deployment and the game launcher."""
from pathlib import Path
import hashlib
import json
import threading
import time

MARKER='dlc-delivery.json'
PAIR='dlc146-legacy139-v1'


def append_log(path,line,lock):
    try:
        with lock:
            with open(path,'a',encoding='utf-8') as stream:
                stream.write(line+'\n')
    except OSError as exc:
        return exc
    return None


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def member(root,name):
    relative=Path(name)
    if not name or relative.is_absolute() or '..' in relative.parts or ':' in name or '\\' in name:
        raise ValueError('Invalid delivery path: '+str(name))
    path=(root/relative).resolve()
    if not path.is_relative_to(root.resolve()):raise ValueError('Delivery path escapes installation')
    if name.startswith('saves/'):raise ValueError('Player saves cannot be delivery members')
    return path


def preflight(root,require_enabled=True):
    root=Path(root).resolve()
    report=json.loads((root/MARKER).read_text(encoding='utf-8'))
    if report.get('pair')!=PAIR or report.get('revision')!=1:
        raise ValueError('Unknown DLC delivery revision')
    if require_enabled and report.get('enabled') is not True:
        raise ValueError('DLC delivery is disabled')
    files=report.get('files')
    required={'GameAssembly.dll','_docs/dlc-full-config/config.json',
        '_docs/dlc-full-config/bootstrap.lua','_docs/dlc-full-config/install.lua',
        '_docs/dlc-full-config/bridge.lua','_docs/dlc-full-config/protocol.lua',
        '_tools/wor_migrated.py','_tools/dlc_delivery.py','_tools/dlc_migrated_entry.py',
        '_tools/dlc_lua_probe.js','_tools/dlc_loopback.js',
        'WOR_Offline/server/dlc_runtime.py','WOR_Offline/server/dlc_min.py',
        'Watcher of Realms_Data/StreamingAssets/Document/Document.unity3d'}
    if not isinstance(files,dict) or not required.issubset(files):
        raise ValueError('Incomplete paired DLC package')
    for name,expected in files.items():
        if sha256(member(root,name))!=expected:raise ValueError('DLC delivery file changed: '+name)
    return report


def environment(root,base):
    preflight(root)
    result=dict(base)
    # Inherited test seasons, alternative configs and recycled clients must not leak.
    for name in ('WOR_DLC_SEASON','WOR_VALIDATION_MAP','WOR_DLC_EXTENSION_CONFIG','WOR_SAVE_PATH'):
        result.pop(name,None)
    result.update(WOR_SAVE_PATH=str(Path(root)/'saves/save.json'),WOR_DLC_MAP_RUNTIME='1',
        WOR_DLC_EXTENSION_CONFIG=str(Path(root)/'_docs/dlc-full-config/config.json'),
        WOR_REUSE_CLIENT='0',WOR_NETFIX='0')
    return result


def compose(root,legacy_patch):
    final="return 'PATCH_OK'"
    if legacy_patch.count(final)!=1:raise ValueError('Unknown legacy patch boundary')
    bootstrap=(Path(root)/'_docs/dlc-full-config/bootstrap.lua').read_text(encoding='utf-8')
    return legacy_patch.replace(final,bootstrap+'\n'+final)


def decode_result(value):
    result=json.loads(value).get('result')
    if result is None:return None
    text=bytes.fromhex(result.get('hex','')).decode('utf-8',errors='replace')
    if (result.get('loadRc')!=0 or result.get('pcallRc')!=0 or result.get('execErr')
            or result.get('stackRestored') is False):
        raise RuntimeError('Paired DLC runtime activation failed: '+str(result.get('execErr') or text))
    return text


class CompletedPatchScript:
    """Adapt fixed-delay legacy helpers to the single-command native bridge."""

    def __init__(self, script, timeout=10, clock=time.monotonic, sleep=time.sleep):
        self.bridge = script.exports_sync
        self.exports_sync = self
        self.timeout, self.clock, self.sleep = timeout, clock, sleep
        self.lock = threading.RLock()
        self.result = None
        self.blocked = False

    def set312(self, source):
        with self.lock:
            if self.blocked:
                raise RuntimeError('Previous native command is still running; further patches blocked')
            self.result = None
            accepted = self.bridge.set312(source)
            deadline = self.clock() + self.timeout
            while True:
                value = self.bridge.get312()
                if json.loads(value).get('result') is not None:
                    self.result = value
                    decode_result(value)
                    return accepted
                if self.clock() >= deadline:
                    cancelled = json.loads(self.bridge.cancel312()).get('cancelled') is True
                    self.blocked = not cancelled
                    raise TimeoutError('Native patch timed out; queued command cancelled' if cancelled
                                       else 'Native patch timed out while running; further patches blocked')
                self.sleep(.05)

    def get312(self):
        with self.lock:
            return self.result or json.dumps({'result': None})


def patch_outcome(name, result):
    text = str(result)
    if text.startswith('ok('):
        state = 'applied'
    elif text.startswith('off('):
        state = 'disabled'
    elif (name == 'apply_title_layout' and text.startswith('timeout(')
          and 'title=missing' in text and 'error=' not in text):
        state = 'not_applicable'
    elif (name == 'apply_lottery_order_patch' and text.startswith('timeout(')
          and 'state=wait;reason=pool-missing' in text):
        state = 'deferred'
    elif (name == 'apply_lottery_order_patch' and text.startswith('set-fail TimeoutError(')
          and 'Native patch timed out; queued command cancelled' in text):
        state = 'deferred'
    else:
        state = 'failed'
    return {'state': state, 'detail': text.replace('\n', ' ')[:600]}
