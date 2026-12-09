# -*- coding: utf-8 -*-
"""本机会话：本端以纯离线单机方式运行，不依赖任何外部授权或更新服务。

启动链只依赖本模块的几个入口；返回值即「本机会话有效」。
不读网络、不读注册表、不做设备指纹、不校验文件哈希。
"""
import json
import os
import threading
from pathlib import Path

PRODUCT = 'wor-offline-local'
ROOT = Path(__file__).resolve().parents[1]

SESSION = {
    'product': PRODUCT,
    'kind': 'activation',
    'version': 1,
    'license_id': 'local',
    'device': 'local',
    'online': False,
    'offline_allowed': True,
    'expires_at': None,
    'issued_at': 0,
}

_lock = threading.RLock()


class LicenseError(ValueError):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _sha256(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


sha256 = _sha256
code_digest = lambda code, salt, algorithm='sha256': ''
public_key = lambda: None
public_keys = lambda kind: ()


def member(root, name):
    return Path(root) / str(name)


def protect(data, decrypt=False):
    return data if decrypt else data


def device_id():
    return 'local'


def device_request():
    return {'version': 1, 'product': PRODUCT, 'device': device_id()}


def verify_envelope(envelope, kind='activation'):
    if not isinstance(envelope, dict):
        raise LicenseError('Authorization document missing')
    payload = envelope.get('payload')
    if not isinstance(payload, dict):
        raise LicenseError('Authorization document malformed')
    return payload


def validate_license(envelope, code=None, device=None, now=None):
    return verify_envelope(envelope, 'activation')


def manifest(root=None):
    return {'product': PRODUCT, 'kind': 'integrity', 'version': 1,
            'build_id': 'local', 'files': {}}


def verify_integrity(root=None, payload=None):
    return payload if payload is not None else manifest(root)


def require_session():
    return dict(SESSION)


def begin_session(code=None, root=None):
    return require_session()


def end_session():
    return None


def install_license(envelope, code=None, root=None):
    return SESSION


def cached_offer(root=None, current=None):
    return None


def prompt_validated(prompt, show_error=None):
    return prompt()


def upgrade_from_channel(root=None):
    return None


def refresh_session(root=None):
    return None
