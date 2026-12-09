# -*- coding: utf-8 -*-
"""中/英角色语音切换器。

用法:
  python _tools/voice_lang.py zh       # 切到中文语音
  python _tools/voice_lang.py en       # 切到英文语音
  python _tools/voice_lang.py status   # 看当前状态
  python _tools/voice_lang.py repair   # 修复被误删的盖章 bank
"""
from pathlib import Path
import sys, shutil, hashlib, json

ROOT = Path(__file__).resolve().parent.parent
AUDIO = ROOT / 'Watcher of Realms_Data' / 'StreamingAssets' / 'Audio'
LANG = ROOT / '_lang'
MARKER = ROOT / 'dlc-delivery.json'
STATE = LANG / 'current.txt'
AUDIO_PREFIX = 'Watcher of Realms_Data/StreamingAssets/Audio/'
BUILD154 = ROOT / '_docs' / 'build154' / '_tree' / 'Audio'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for c in iter(lambda: f.read(1 << 20), b''): h.update(c)
    return h.hexdigest()


def sealed_banks():
    """盖章清单里的 Audio bank 名(小写) -> 期望 sha256。绝不能删这些文件。"""
    report = json.loads(MARKER.read_text(encoding='utf-8'))
    out = {}
    for name, want in (report.get('files') or {}).items():
        norm = name.replace('\\', '/')
        rel = norm[len(AUDIO_PREFIX):] if norm.startswith(AUDIO_PREFIX) else ''
        # 只要根目录 bank(rel 里没有 '/'),子目录 de/fr/ru 的多语言副本不参与
        if rel and '/' not in rel and rel.endswith('.bnk'):
            out[rel.lower()] = (rel, want)
    return out


def banks(folder):
    """大小写不敏感地收集 *_vo.bnk / *_Vo.bnk。"""
    out = {}
    if not folder.is_dir(): return out
    for p in folder.iterdir():
        if p.is_file() and p.name.lower().endswith('_vo.bnk'):
            out[p.name.lower()] = p
    return out


def restamp():
    report = json.loads(MARKER.read_text(encoding='utf-8'))
    files = report.get('files') or {}
    changed = []
    for name in list(files):
        norm = name.replace('\\', '/')
        if norm.startswith(AUDIO_PREFIX) and norm.endswith('.bnk'):
            path = ROOT / norm
            if path.is_file():
                got = sha256(path)
                if files[name] != got:
                    files[name] = got
                    changed.append(norm)
    if changed:
        import time
        backup = MARKER.with_name(MARKER.name + '.bak_lang_' + time.strftime('%Y%m%d_%H%M%S'))
        shutil.copy2(MARKER, backup)
        MARKER.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    return changed


def repair():
    """恢复盖章清单里缺失/不符的 bank:优先从 build154 原始树取。"""
    sealed = sealed_banks()
    fixed = []
    for low, (real, want) in sealed.items():
        dst = AUDIO / real
        if dst.is_file() and sha256(dst) == want:
            continue
        candidates = [BUILD154 / real, LANG / 'en' / real, LANG / 'zh' / real]
        # 大小写不敏感地在候选目录里找
        for d in (BUILD154, LANG/'en', LANG/'zh'):
            for p in d.iterdir() if d.is_dir() else []:
                if p.name.lower() == low:
                    candidates.append(p)
        done = False
        for c in candidates:
            if c.is_file() and sha256(c) == want:
                shutil.copy2(c, dst)
                fixed.append(real)
                done = True
                break
        if not done:
            print('无法修复(找不到匹配原件): ' + real)
    print('修复完成: %d 个' % len(fixed))
    return 0


def switch(target):
    src = LANG / target
    if not src.is_dir():
        print('缺少语音库: ' + str(src)); return 1
    wanted = banks(src)
    sealed = sealed_banks()
    applied = kept = 0
    for low, p in wanted.items():
        dst = AUDIO / p.name
        if dst.is_file() and sha256(dst) == sha256(p):
            continue
        shutil.copy2(p, dst)
        applied += 1
    # 只清理「非盖章、且另一种语言有而当前语言没有」的 bank。
    # 盖章清单里的文件一律保留,且中文库缺失的 bank 保留英文版。
    other = banks(LANG / ('en' if target == 'zh' else 'zh'))
    for low, dst in banks(AUDIO).items():
        if low in sealed or low in wanted:
            continue
        if low in other:
            dst.unlink()
            kept += 1
    changed = restamp()
    STATE.write_text(target, encoding='utf-8')
    print('已切换到 %s 语音: 写入 %d, 清理 %d, 重盖章 %d' % (target, applied, kept, len(changed)))
    return 0


def status():
    cur = STATE.read_text(encoding='utf-8').strip() if STATE.exists() else '(未设置)'
    installed = banks(AUDIO)
    zh, en = banks(LANG/'zh'), banks(LANG/'en')
    zh_hits = sum(1 for n in installed if n in zh and sha256(AUDIO/zh[n].name)==sha256(zh[n]))
    en_hits = sum(1 for n in installed if n in en and sha256(AUDIO/en[n].name)==sha256(en[n]))
    sealed = sealed_banks()
    missing = [real for low,(real,want) in sealed.items()
               if not (AUDIO/real).is_file() or sha256(AUDIO/real)!=want]
    print('当前语言: %s' % cur)
    print('Audio 目录 vo bank 数: %d' % len(installed))
    print('匹配中文库: %d / %d' % (zh_hits, len(zh)))
    print('匹配英文库: %d / %d' % (en_hits, len(en)))
    print('盖章 bank 异常: %d' % len(missing))
    for m in missing[:10]: print('  ! ' + m)
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    args = [a.lower() for a in sys.argv[1:]]
    if not args:
        print(__doc__); sys.exit(0)
    cmd = args[0]
    if cmd in ('zh','cn','中文'):
        sys.exit(switch('zh'))
    elif cmd in ('en','英文'):
        sys.exit(switch('en'))
    elif cmd in ('status','状态','s'):
        sys.exit(status())
    elif cmd in ('repair','修复'):
        sys.exit(repair())
    else:
        print('未知命令: ' + cmd); sys.exit(2)
