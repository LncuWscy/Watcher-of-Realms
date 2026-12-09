"""Opt-in, checksum-verified content for a matching client version."""
import hashlib
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
_PROFILE = None
_TABLES = {}


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def profile():
    global _PROFILE
    directory = os.environ.get('WOR_CONTENT_PROFILE')
    if not directory:
        return None
    if _PROFILE is None:
        path = Path(directory).resolve()
        report = json.loads((path / 'profile.json').read_text(encoding='utf-8'))
        if report.get('status') != 'adapted_not_activated':
            raise ValueError('Content profile is not a completed adaptation')
        version_file = ROOT / 'Watcher of Realms_Data/StreamingAssets/version/windows/realversion.xml'
        client_version = ET.parse(version_file).getroot().get('realversion')
        if report.get('version') != client_version:
            raise ValueError('Content profile does not match the installed client')
        configs = report.get('config_sha256') or {}
        if set(configs) != {'cfg469.json', 'cfgdata.json'}:
            raise ValueError('Content profile is missing derived configuration checksums')
        for filename, digest in configs.items():
            if checksum(path / filename) != digest:
                raise ValueError('Derived configuration checksum mismatch: ' + filename)
        for variable, filename in [('WOR_CFG469', 'cfg469.json'), ('WOR_CFGDATA', 'cfgdata.json')]:
            configured = os.environ.get(variable)
            if not configured or Path(configured).resolve() != path / filename:
                raise ValueError('Matched content requires its own ' + variable)
        _PROFILE = (path, report)
    return _PROFILE


def load_table(name, legacy_path):
    selected = profile()
    if selected is None:
        return None
    if not name or not all(c.isascii() and (c.isalnum() or c == '_') for c in name):
        raise ValueError('Unsafe content table name')
    directory, report = selected
    entry = report['tables'].get(name)
    if entry is None:
        raise ValueError('Table missing from matched content profile: ' + name)
    if not entry['exported']:
        # Only byte-identical legacy tables may use the old decoder.
        if entry['change'] != 'same' or checksum(Path(legacy_path)) != entry['sha256']:
            raise ValueError('Unadapted changed table cannot fall back: ' + name)
        return None
    if name not in _TABLES:
        path = directory / 'muf_export' / (name + '.json')
        if checksum(path) != entry['profile_json_sha256']:
            raise ValueError('Content export checksum mismatch: ' + name)
        document = json.loads(path.read_text(encoding='utf-8'))
        header, rows = document['hdr'], document['rows']
        if len(header) != len(set(header)) or len(rows) != entry['rows']:
            raise ValueError('Invalid content table dimensions: ' + name)
        if any(len(row) != len(header) for row in rows):
            raise ValueError('Invalid content row width: ' + name)
        named_rows = [dict(zip(header, row)) for row in rows]
        for row in named_rows:
            for alias, field in zip(entry.get('legacy_key_names') or [], entry.get('key_fields') or []):
                if alias in row and row[alias] != row[field]:
                    raise ValueError('Conflicting legacy key alias: ' + name)
                row[alias] = row[field]
        _TABLES[name] = {'name': name, 'rows': named_rows,
                         'row_count': len(rows), 'reason': '', 'profile_version': report['version']}
    return _TABLES[name]
