"""GM 面板图标服务：精灵名 → PNG（从游戏图集按需抽取，落盘缓存）。

公开 API：CACHE_DIR / index / bundle_of / cached_path / extract / stats / prewarm / start_prewarm。
"""

from __future__ import annotations

import collections
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

try:
    from PIL import Image
except Exception:  # noqa: BLE001 - 缺 Pillow 时 extract 只返回 None
    Image = None

_ROOT = Path(__file__).resolve().parents[1]
UI_DIR = Path(
    os.environ.get("WOR_UI_DIR")
    or str(_ROOT / "Watcher of Realms_Data" / "StreamingAssets" / "UI")
)
CACHE_DIR = Path(
    os.environ.get("WOR_GM_ICON_DIR") or str(_ROOT / "_docs" / "gm_icons")
)
INDEX_FILE = CACHE_DIR / ".index.json"

# 按优先级排列：靠前的图集先占名字，索引里同名只记第一次出现的图集。
BUNDLES = (
    "Atlas_Item.unity3d",          # 53 个 Item_*
    "Atlas_Item_Part.unity3d",     # 2389 个，含大部分 Item_*
    "Atlas_HeroCard.unity3d",      # 49 个 HeroHead_*
    "Atlas_HeroCard_Part.unity3d", # 881 个 HeroHead_*
    "Atlas_EquipBase.unity3d",     # 101 个 icon_suit_* 等
    "Atlas_Artifact.unity3d",      # 32 个
)
BUNDLE_PRIORITY = {os.path.basename(b): i for i, b in enumerate(BUNDLES)}
MAX_SIDE = 160
PREWARM_PREFIXES = ("Item_", "HeroHead_")
# 实测：Atlas_Item_Part 单个 Environment 常驻约 950MB（load 即解压整包，del 后 RSS 也不归还）。
# 所以只允许同时留 2 个，且 .index.json 就是为了让重启不用再扫一遍全量图集。
_ENV_CACHE_MAX = 2

_BAD_CHARS = re.compile(r'[/\\:*?"<>|]')

_lock = threading.RLock()
_index: dict[str, str] | None = None
_envs: "collections.OrderedDict[str, object]" = collections.OrderedDict()
_warned: set[str] = set()
_prewarm_thread: threading.Thread | None = None
_prewarm_done = False


def _warn(msg: str) -> None:
    """同一个原因只往 stderr 打一次。"""
    if msg in _warned:
        return
    _warned.add(msg)
    print(f"[gm_icons] {msg}", file=sys.stderr)


def _safe_name(name: str) -> str:
    return _BAD_CHARS.sub("_", name).rstrip(" .")


_PLACEHOLDER = None


def placeholder() -> str:
    """缺图兜底：画一张中性方块，避免页面出现裂图。"""
    global _PLACEHOLDER
    if _PLACEHOLDER and os.path.isfile(_PLACEHOLDER):
        return _PLACEHOLDER
    path = CACHE_DIR / "_placeholder.png"
    if path.is_file():
        _PLACEHOLDER = str(path)
        return _PLACEHOLDER
    if Image is None:
        return None
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (96, 96), (26, 32, 44, 255))
    px = img.load()
    for y in range(96):
        for x in range(96):
            if (x - 48) ** 2 + (y - 48) ** 2 < 30 ** 2:
                px[x, y] = (58, 68, 88, 255)
    img.save(path)
    _PLACEHOLDER = str(path)
    return _PLACEHOLDER


def _png_path(name: str) -> Path:
    return CACHE_DIR / (_safe_name(name) + ".png")


def _atomic_save(img, path: Path) -> None:
    tmp = path.with_name(path.name + f".tmp{os.getpid()}_{threading.get_ident()}")
    img.save(tmp, "PNG", optimize=True)
    os.replace(tmp, path)


def _load_env(bundle: str):
    """按 bundle 文件名加载 UnityPy Environment；失败返回 None。"""
    path = UI_DIR / bundle
    if not path.is_file():
        _warn(f"missing atlas: {path}")
        return None
    try:
        import UnityPy
    except Exception as exc:  # noqa: BLE001 - 缺依赖不该炸调用方
        _warn(f"UnityPy unavailable: {exc}")
        return None
    try:
        return UnityPy.load(str(path))
    except Exception as exc:  # noqa: BLE001
        _warn(f"load failed: {bundle}: {exc}")
        return None


def _env(bundle: str):
    """取（或加载）bundle 的 Environment，LRU 只留 _ENV_CACHE_MAX 个。"""
    env = _envs.get(bundle)
    if env is not None:
        _envs.move_to_end(bundle)
        return env
    env = _load_env(bundle)
    if env is None:
        return None
    _envs[bundle] = env
    while len(_envs) > _ENV_CACHE_MAX:
        _envs.popitem(last=False)
    return env


def _sprites(env):
    for obj in env.objects:
        if obj.type.name == "Sprite":
            yield obj.read()


def _write_index(idx: dict[str, str]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = INDEX_FILE.with_name(INDEX_FILE.name + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, INDEX_FILE)


def index() -> dict:
    """{sprite_name: bundle_basename}，惰性构建并落盘 .index.json。"""
    global _index
    with _lock:
        if _index is not None:
            return _index
        if INDEX_FILE.is_file():
            try:
                loaded = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and loaded:
                    _index = {str(k): str(v) for k, v in loaded.items()}
                    return _index
            except Exception as exc:  # noqa: BLE001 - 坏索引就重建
                _warn(f"bad index cache, rebuilding: {exc}")
        idx: dict[str, str] = {}
        for bundle in BUNDLES:
            env = _load_env(bundle)
            if env is None:
                continue
            base = os.path.basename(bundle)
            try:
                for sprite in _sprites(env):
                    name = sprite.m_Name
                    if name:
                        idx.setdefault(name, base)
            except Exception as exc:  # noqa: BLE001
                _warn(f"scan failed: {bundle}: {exc}")
            del env  # 扫描完立刻释放，别把大图集滞留在内存
        if idx:
            try:
                _write_index(idx)
            except Exception as exc:  # noqa: BLE001
                _warn(f"index write failed: {exc}")
        else:
            _warn("empty sprite index (no atlas readable)")
        _index = idx
        return _index


def bundle_of(name: str) -> str | None:
    return index().get(name)


def cached_path(name: str) -> str | None:
    path = _png_path(name)
    return str(path) if path.is_file() else None


def peek_bundle(name: str):
    """索引**就绪**时返回 bundle 名 / None（图集里没这个 id）。

    索引还没落盘时返回 False —— 因为 index() 会扫 6 个图集、8.4 秒并全程持锁，
    HTTP 请求路径上绝不能触发它（客户包里缓存被排除，首次启动索引一定缺失）。
    """
    if _index is None and not INDEX_FILE.is_file():
        return False
    return index().get(name)


def extract(name: str) -> str | None:
    """抽取单张精灵写 PNG，返回路径；找不到/失败返回 None。"""
    with _lock:
        hit = cached_path(name)
        if hit:
            return hit
        if Image is None:
            _warn("Pillow unavailable")
            return None
        bundle = index().get(name)
        if not bundle:
            return None
        env = _env(bundle)
        if env is None:
            return None
        try:
            for sprite in _sprites(env):
                if sprite.m_Name != name:
                    continue
                img = sprite.image
                if img is None:
                    _warn(f"no image data: {name}")
                    return None
                img = img.convert("RGBA")
                if max(img.size) > MAX_SIDE:
                    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                path = _png_path(name)
                _atomic_save(img, path)
                return str(path)
        except Exception as exc:  # noqa: BLE001
            _warn(f"extract failed: {name}: {exc}")
            return None
        if not any(k.startswith("index/atlas mismatch") for k in _warned):
            _warn(f"index/atlas mismatch: {name} not in {bundle}")
        return None


def stats() -> dict:
    with _lock:
        size = len(index())
    cached = 0
    if CACHE_DIR.is_dir():
        cached = sum(1 for _ in CACHE_DIR.glob("*.png"))
    return {"index_size": size, "cached": cached, "warm": bool(_prewarm_done)}


def stats_fast() -> dict:
    """给 /api/status 用的版本：**绝不触发索引重建**。

    实测 .index.json 缺失时 index() 要扫 6 个图集、8.4 秒，而且全程持 _lock ——
    面板每 5 秒轮询一次 /api/status，撞上就是一次 8 秒卡死（客户端的
    「转很久的圈」有一半来自这里，客户包里 _docs/gm_icons 是整目录排除的，
    所以首次启动 .index.json 一定不存在）。
    这里只读已落盘的索引文件和目录项，缺了就报 0，重建交给后台/预铺脚本。
    """
    size = len(_index) if _index is not None else 0
    if not size:
        try:
            size = len(json.loads(INDEX_FILE.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001 - 没有/坏了就报 0，不重建
            size = 0
    cached = 0
    try:
        cached = sum(1 for _ in CACHE_DIR.glob("*.png"))
    except OSError:
        cached = 0
    return {"index_size": size, "cached": cached,
            "warm": bool(_prewarm_done), "ready": bool(size)}


def _prewarm_targets() -> list[str]:
    idx = index()
    names = [n for n in idx if n.startswith(PREWARM_PREFIXES)]
    names.sort(key=lambda n: BUNDLE_PRIORITY.get(idx[n], 99))  # 同图集连续抽，LRU 不抖动
    return names


def prewarm(limit: int | None = None) -> int:
    """同步预热 Item_* / HeroHead_*，返回本次抽了多少张。"""
    global _prewarm_done
    done = 0
    try:
        for n in _prewarm_targets():
            if limit is not None and done >= limit:
                break
            if cached_path(n):  # 锁内查询，避免与 extract 抢
                continue
            if extract(n):
                done += 1
            if done % 20 == 0:
                time.sleep(0.01)  # 让出 CPU
    finally:
        _prewarm_done = True
    return done


def start_prewarm(limit: int | None = None) -> None:
    """起后台线程预热；已在跑就不重复起。"""
    global _prewarm_thread, _prewarm_done
    with _lock:
        if _prewarm_thread is not None and _prewarm_thread.is_alive():
            return
        _prewarm_done = False
        _prewarm_thread = threading.Thread(
            target=prewarm, args=(limit,), name="gm-icons-prewarm", daemon=True
        )
        _prewarm_thread.start()


# ---------------------------------------------------------------- 自检
# 输出全用 ASCII：Windows 控制台按 CP936/UTF-8 混着解码，中文容易显示成乱码。

def _selftest() -> int:
    fails: list[str] = []
    t0 = time.perf_counter()
    idx = index()
    build_ms = (time.perf_counter() - t0) * 1000
    print(f"[1] index: {len(idx)} sprites, build/hit {build_ms:.0f}ms")
    print(f"    sample: {list(idx)[:3]}")
    if len(idx) < 3000:
        fails.append(f"index_size {len(idx)} < 3000")

    name = "Item_0001"
    old = cached_path(name)
    if old:
        os.remove(old)  # 确保这次是真抽

    t = time.perf_counter()
    path = extract(name)
    ms = (time.perf_counter() - t) * 1000
    print(f"[2] extract({name}) -> {path}  {ms:.1f}ms  bundle={bundle_of(name)}")
    if not path or not os.path.isfile(path):
        fails.append(f"extract({name}) produced no file: {path}")
    else:
        with open(path, "rb") as fh:
            magic = fh.read(8)
        if magic != b"\x89PNG\r\n\x1a\n":
            fails.append(f"bad PNG magic: {magic!r}")
        try:
            from PIL import Image

            with Image.open(path) as im:
                size = im.size
                print(f"    PNG bytes={os.path.getsize(path)} size={size} mode={im.mode}")
                if not (size[0] > 0 and size[1] > 0):
                    fails.append(f"bad PNG size: {size}")
                if max(size) > MAX_SIDE:
                    fails.append(f"PNG larger than {MAX_SIDE}: {size}")
        except Exception as exc:  # noqa: BLE001
            fails.append(f"PIL cannot open the PNG: {exc}")

    # 命中缓存：测 3 次取最小，排除系统调度抖动
    times = []
    for _ in range(3):
        t = time.perf_counter()
        again = extract(name)
        times.append((time.perf_counter() - t) * 1000)
    print(f"[3] cached extract x3: {' '.join(f'{v:.3f}ms' for v in times)}")
    if again != path:
        fails.append(f"cached path mismatch: {again} != {path}")
    if min(times) >= 5:
        fails.append(f"cached hit min {min(times):.3f}ms >= 5ms")

    try:
        missing = extract("不存在的精灵_x")
        print(f"[4] extract(<nonexistent name>) -> {missing!r}")
        if missing is not None:
            fails.append(f"nonexistent name returned {missing!r}")
    except Exception as exc:  # noqa: BLE001
        fails.append(f"nonexistent name raised: {exc}")

    # 三张实抽（各来自不同图集，顺带证明跨 bundle 缓存轮换可用）
    picks = ["Item_0004", "HeroHead_2004", "icon_suit_AttackAnger_box"]
    picks = [p for p in picks if p in idx] or [n for n in list(idx) if n != name][:3]
    print("[5] real extraction timings:")
    for p in picks:
        old = cached_path(p)
        if old:
            os.remove(old)
        t = time.perf_counter()
        got = extract(p)
        ms = (time.perf_counter() - t) * 1000
        print(f"    {p:<28} {ms:8.1f}ms  {str(bundle_of(p)):<26} {'ok' if got else 'FAIL'}")
        if not got:
            fails.append(f"real extraction failed: {p}")

    st = stats()
    print(f"[6] stats() = {st}")

    if fails:
        print("\nFAILED:")
        for f in fails:
            print(f"  - {f}")
        return 1
    print("\nALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
