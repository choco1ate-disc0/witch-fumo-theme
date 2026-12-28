#!/usr/bin/env python3
"""Core paths, constants, connection tiers, quota/audio utilities, and OS helpers for Fumo desktop pet."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image
from PySide6 import QtCore, QtGui, QtSvg

if sys.platform == "win32":
    import winsound
else:
    winsound = None  # type: ignore[assignment]

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
OUTFITS_PATH = PLUGIN_ROOT / "outfits.json"
STATE_PATH = PLUGIN_ROOT / "state.json"
PET_PREFS_PATH = Path(__file__).resolve().parent / "pet-prefs.json"
LOGO_SVG_PATH = PLUGIN_ROOT / "assets" / "logo.svg"
SOUNDS_DIR = PLUGIN_ROOT / "assets" / "sounds"

HOME_DIR = Path.home()
HAKIMI_PREFS_PATH = HOME_DIR / ".agent-theme" / "gemini-loop" / "prefs.json"
POWERTOOLS_QUOTA_PATH = HOME_DIR / ".gemini" / "antigravity" / "plugin_data" / "agy-powertools" / "quota-samples.json"

REGULAR_REACTIONS = ["smug", "pout", "shy", "happy"]
COMBO_WINDOW_SEC = 1.80
COMBO_THRESHOLD = 4
MIN_CLICK_GAP_SEC = 0.08
QUOTA_REVEAL_SEC = 4.60

# Death Stranding inspired plush Like & 5-Star Connection settings
LIKE_BURST_SEC = 4.50
LIKE_HOVER_GRACE_MS = 300
LIKE_SETTLE_SEC = 2.30
LIKE_RETURN_BUBBLE_SEC = 3.60
LIKE_RETURN_AMOUNT = 10
LIKE_MAX_STEP = 15
MAX_LIKE_FLOATERS = 28
MAX_SPARKLES = 44
MAX_RIPPLES = 10

# (min_total_likes, star_level, title) for Stars 0..5
CONNECTION_TIERS: list[tuple[int, int, str]] = [
    (0, 0, "初识同行者"),
    (20, 1, "熟络搭档"),
    (100, 2, "默契伙伴"),
    (300, 3, "羁绊旅人"),
    (700, 4, "星途挚友"),
    (1500, 5, "满星连接"),
]

# Long-term progression after Star 5: +500 likes per star, new title & accessory every 10 stars
POST_FIVE_STAR_STEP = 500
DECADE_MILESTONE_TITLES: dict[int, str] = {
    10: "星穹旅伴",
    20: "月辉挚友",
    30: "织星魔女",
    40: "永夜领航者",
    50: "星海传奇",
}

RETURN_LIKE_DIALOGUES: list[str] = [
    "盯屏幕这么久没摸鱼，勉强算你合格。",
    "干活节奏挺稳嘛，顺手赏你十个赞。",
    "别光顾着敲键盘，起来喝口水再接着卷。",
    "今天这效率还凑合，本小姐批准加鸡腿。",
    "陪你坐了半小时，礼尚往来回你十个赞。",
    "脑子转太快容易冒烟，歇十秒钟不亏。",
]

ENTRANCE_DIALOGUES: list[str] = [
    "久等啦满星搭档，本尊亲自登场咯。",
    "星芒就位！从玩偶形态变回来真轻松。",
    "既然刷到满星了，今天由本小姐亲自坐镇。",
    "哼哼，看看谁把灰之魔女本人请出来了？",
]

# Tiered post-like dialogues (including 1-like minimalist Easter egg & 40+ overdrive Easter egg)
LIKE_SETTLE_DIALOGUES: dict[str, list[str]] = {
    "egg_one": [
        "……就一下？手指头是按完就抽筋了吗。",
        "一个赞也敢拿出手，你这是在打发路边野猫吗。",
        "叮，敷衍奖颁发给你，下次记得多点两下。",
        "精准点一下就停，你是来测按钮坏没坏的吧。",
    ],
    "low": [
        "这点赞数塞牙缝都不够，算了勉强收下。",
        "行吧，看在你百忙之中抽空点几下的份上。",
        "才 {n} 个？你的手速平时写代码也这么佛系吗。",
    ],
    "mid": [
        "哼哼，手感不错嘛，今天算你懂事。",
        "收到啦，作为回礼祝你今天少遇几个离谱 Bug。",
        "{n} 个赞收进小金库，本小姐心情肉眼可见变好了。",
    ],
    "high": [
        "这么卖力夸我，是不是准备求我帮你干活了？",
        "哎呀，手速挺诚实嘛，本小姐勉为其难多陪你一会儿。",
        "一气呵成送了 {n} 个赞，算你有眼光。",
    ],
    "egg_overdrive": [
        "停、停一下！4.5 秒点 {n} 下，你鼠标微动不要钱吗……",
        "喂！连点器成精了吧，本小姐脸都要被你点热了……",
        "收到收到！{n} 个赞全塞满口袋了，手腕记得甩两下别抽筋。",
        "这手速去送快递都能拿 SSS 评价了，算你狠……",
    ],
}

REACTION_DIALOGUES: dict[str, list[str]] = {
    "smug": [
        "哼哼，眼光不错嘛，今天状态满分。",
        "怎么样，是不是被本小姐折服了？",
        "这点小事，交给我自然手到擒来。",
        "夸我之前，先想想准备了什么报酬。",
    ],
    "pout": [
        "喂，别突然戳脸呀，毛都要弄乱了。",
        "哼，再乱动我可要收出场费了。",
        "耳朵很敏感的，不许随便碰。",
        "真是的，闲着没事就来招惹我吗？",
    ],
    "shy": [
        "干、干嘛一直盯着我看啦……",
        "靠这么近很犯规的好不好……",
        "才不是因为开心尾巴才晃的！",
        "好啦好啦，知道你喜欢我了。",
    ],
    "happy": [
        "心情不错，今天代码肯定一路绿灯！",
        "好耶，顺便休息一分钟喝口茶吧？",
        "魔法加持完毕，Bug 统统退散！",
        "有我陪着，干活也没那么无聊吧？",
    ],
    "eyeroll": [
        "够了哦，戳上瘾了是吧？手不酸吗。",
        "哈啊……再戳就把你代码全变乱码。",
        "你到底是来干活的，还是来当点读机的？",
        "停手停手，尾巴毛都要炸起来了！",
    ],
}


@dataclass
class SparkleParticle:
    x: float
    y: float
    vx: float
    vy: float
    size: float
    born: float
    life: float
    color: QtGui.QColor
    kind: str = "star"


@dataclass
class ClickRipple:
    x: float
    y: float
    born: float
    life: float
    max_radius: float
    color: QtGui.QColor
    double_ring: bool = False


@dataclass
class LikeFloater:
    x: float
    y: float
    vx: float
    vy: float
    born: float
    life: float
    text: str
    color: QtGui.QColor
    star_color: QtGui.QColor
    scale: float = 1.0


def likes_for_star(star_level: int) -> int:
    """Return minimum total likes required to reach a given star level (supports infinite Star 6+)."""
    lvl = max(0, int(star_level))
    for threshold, star, _title in CONNECTION_TIERS:
        if star == lvl:
            return threshold
    base_five = CONNECTION_TIERS[-1][0]
    return base_five + (lvl - 5) * POST_FIVE_STAR_STEP


def format_star_badge(stars: int) -> str:
    """Format star count: 5-slot stars for 0..5, then compact '★×n' for 6+."""
    s = max(0, int(stars))
    if s <= 5:
        return ("★" * s) + ("☆" * (5 - s))
    return f"★×{s}"


def format_star_short(stars: int) -> str:
    """Short star label for tags and milestone hints ('★3' for <=5, '★×10' for >5)."""
    s = max(0, int(stars))
    return f"★×{s}" if s > 5 else f"★{s}"


def title_for_star(stars: int) -> str:
    """Return connection title; awards a fresh milestone title every 10 stars after Star 5."""
    s = max(0, int(stars))
    if s <= 5:
        return CONNECTION_TIERS[s][2]
    if s < 10:
        return CONNECTION_TIERS[-1][2]
    decade = (s // 10) * 10
    if decade in DECADE_MILESTONE_TITLES:
        return DECADE_MILESTONE_TITLES[decade]
    return f"星海传奇 · {decade}星"


def next_decade_milestone(stars: int) -> int:
    """Return next multiple-of-10 milestone star strictly above current stars (e.g. 5->10, 10->20)."""
    s = max(0, int(stars))
    return ((s // 10) + 1) * 10


def compute_connection_status(total_likes: int) -> tuple[int, str, float, int]:
    """Return (stars 0..inf, title, progress 0..1 within current star, likes_needed_for_next)."""
    likes = max(0, int(total_likes))
    base_five = CONNECTION_TIERS[-1][0]
    if likes < base_five:
        cur_idx = 0
        for idx, (threshold, _star, _title) in enumerate(CONNECTION_TIERS):
            if likes >= threshold:
                cur_idx = idx
        cur_thresh, stars, title = CONNECTION_TIERS[cur_idx]
        next_thresh = CONNECTION_TIERS[cur_idx + 1][0]
        span = max(1, next_thresh - cur_thresh)
        progress = max(0.0, min(1.0, (likes - cur_thresh) / float(span)))
        return stars, title, progress, max(0, next_thresh - likes)

    extra = likes - base_five
    extra_stars = extra // POST_FIVE_STAR_STEP
    stars = 5 + extra_stars
    rem = extra % POST_FIVE_STAR_STEP
    progress = max(0.0, min(1.0, rem / float(POST_FIVE_STAR_STEP)))
    need_next = POST_FIVE_STAR_STEP - rem
    return stars, title_for_star(stars), progress, need_next


def smootherstep(t: float) -> float:
    x = max(0.0, min(1.0, t))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


_LAST_SOUND_TS: dict[str, float] = {}


def play_sound_async(filename: str, enabled: bool, min_gap_sec: float = 0.055) -> None:
    """Play local WAV asynchronously via native Windows audio with burst-glitch protection."""
    if not enabled or winsound is None:
        return
    now = time.monotonic()
    if now - _LAST_SOUND_TS.get(filename, 0.0) < min_gap_sec:
        return
    _LAST_SOUND_TS[filename] = now
    wav_path = SOUNDS_DIR / filename
    if not wav_path.exists():
        return
    try:
        flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
        winsound.PlaySound(str(wav_path), flags)
    except Exception:
        pass


def format_countdown(reset_epoch_sec: float, fallback_text: str = "") -> str:
    if reset_epoch_sec and reset_epoch_sec > 0:
        remain = int(round(reset_epoch_sec - time.time()))
        if remain <= 0:
            return "即将刷新"
        days, rem = divmod(remain, 86400)
        hours, rem = divmod(rem, 3600)
        mins = max(1, rem // 60)
        if days > 0:
            return f"{days}天{hours}h后刷新"
        if hours > 0:
            return f"{hours}h {mins}m后刷新"
        return f"{mins}m后刷新"
    return fallback_text or "满额"


def format_age(updated_ms: float) -> str:
    if not updated_ms or updated_ms <= 0:
        return "未同步"
    delta = max(0, int(time.time() - updated_ms / 1000.0))
    if delta < 90:
        return "刚刚同步"
    if delta < 3600:
        return f"{delta // 60}分钟前"
    if delta < 86400:
        return f"{delta // 3600}小时前"
    return f"{delta // 86400}天前"


def quota_tone_hex(pct: float, dark: bool) -> str:
    if pct >= 50:
        return "#7AD0C6" if dark else "#216B66"
    if pct >= 20:
        return "#ECC382" if dark else "#9E6718"
    return "#F59AB4" if dark else "#B0365A"


_QUOTA_CACHE_LOCK = threading.Lock()
_QUOTA_CACHE_MTIMES: tuple[float, float] = (-1.0, -1.0)
_QUOTA_CACHE_DATA: dict[str, Any] = {"planName": "", "updatedAtMs": 0, "source": "", "models": []}


def read_local_quota() -> dict[str, Any]:
    """Read freshest local quota snapshot with mtime caching so unchanged JSON files are never re-parsed."""
    global _QUOTA_CACHE_MTIMES, _QUOTA_CACHE_DATA
    try:
        m_hak = HAKIMI_PREFS_PATH.stat().st_mtime if HAKIMI_PREFS_PATH.exists() else 0.0
    except OSError:
        m_hak = 0.0
    try:
        m_pow = POWERTOOLS_QUOTA_PATH.stat().st_mtime if POWERTOOLS_QUOTA_PATH.exists() else 0.0
    except OSError:
        m_pow = 0.0

    with _QUOTA_CACHE_LOCK:
        if (m_hak, m_pow) == _QUOTA_CACHE_MTIMES and _QUOTA_CACHE_DATA:
            cached_models = []
            for m in _QUOTA_CACHE_DATA.get("models") or []:
                mc = dict(m)
                mc["resetText"] = format_countdown(float(mc.get("resetEpochSec") or 0), mc.get("resetText", ""))
                cached_models.append(mc)
            return {**_QUOTA_CACHE_DATA, "models": cached_models}

    candidates: list[dict[str, Any]] = []

    if HAKIMI_PREFS_PATH.exists():
        try:
            raw = json.loads(HAKIMI_PREFS_PATH.read_text(encoding="utf-8"))
            sq = raw.get("savedQuota")
            if isinstance(sq, dict) and isinstance(sq.get("models"), list) and sq["models"]:
                updated_ms = float(sq.get("updatedAt") or 0)
                items = []
                for m in sq["models"]:
                    if not isinstance(m, dict):
                        continue
                    pct = float(m.get("pct", 0))
                    reset_sec = float(m.get("resetEpochSec") or 0)
                    items.append({
                        "name": str(m.get("name", "")).replace(" · ", " "),
                        "group": str(m.get("group", "")),
                        "window": str(m.get("window", "")),
                        "pct": max(0, min(100, int(round(pct)))),
                        "resetEpochSec": reset_sec,
                        "resetText": format_countdown(reset_sec, str(m.get("reset", ""))),
                    })
                if items:
                    candidates.append({
                        "planName": str(sq.get("planName") or "Antigravity"),
                        "updatedAtMs": updated_ms,
                        "source": "prefs.json",
                        "models": items,
                    })
        except Exception:
            pass

    if POWERTOOLS_QUOTA_PATH.exists():
        try:
            arr = json.loads(POWERTOOLS_QUOTA_PATH.read_text(encoding="utf-8"))
            if isinstance(arr, list) and arr:
                latest_by_pool: dict[str, dict[str, Any]] = {}
                max_at = 0.0
                for entry in arr:
                    if not isinstance(entry, dict) or not entry.get("active", True):
                        continue
                    eid = str(entry.get("id", ""))
                    pool = eid.split("::", 1)[-1] if "::" in eid else eid
                    at_ms = float(entry.get("lastAt") or 0)
                    if at_ms > max_at:
                        max_at = at_ms
                    prev = latest_by_pool.get(pool)
                    if prev is None or at_ms >= float(prev.get("lastAt") or 0):
                        latest_by_pool[pool] = entry

                items = []
                for pool, entry in latest_by_pool.items():
                    cp = entry.get("pendingCheckpoint") or (entry.get("checkpoints") or [{}])[-1]
                    frac = float(cp.get("fraction", 0.0))
                    reset_sec = float(entry.get("resetTimeMs") or 0) / 1000.0
                    is_5h = "5h" in pool.lower()
                    group = "Claude/GPT" if ("claude" in pool.lower() or "gpt" in pool.lower()) else "Gemini"
                    win_label = "5h额度" if is_5h else "周额度"
                    items.append({
                        "name": f"{group} {win_label}",
                        "group": group,
                        "window": "5h" if is_5h else "weekly",
                        "pct": max(0, min(100, int(round(frac * 100.0)))),
                        "resetEpochSec": reset_sec,
                        "resetText": format_countdown(reset_sec),
                    })
                if items:
                    candidates.append({
                        "planName": "Antigravity",
                        "updatedAtMs": max_at,
                        "source": "quota-samples.json",
                        "models": items,
                    })
        except Exception:
            pass

    if not candidates:
        empty = {"planName": "", "updatedAtMs": 0, "source": "", "models": []}
        with _QUOTA_CACHE_LOCK:
            _QUOTA_CACHE_MTIMES = (m_hak, m_pow)
            _QUOTA_CACHE_DATA = empty
        return empty

    best = max(candidates, key=lambda c: float(c.get("updatedAtMs") or 0))

    def sort_key(m: dict[str, Any]) -> tuple[int, int]:
        g_ord = 0 if "gemini" in m["group"].lower() else 1
        w_ord = 0 if m["window"] == "5h" else 1
        return (g_ord, w_ord)

    best["models"] = sorted(best["models"], key=sort_key)
    with _QUOTA_CACHE_LOCK:
        _QUOTA_CACHE_MTIMES = (m_hak, m_pow)
        _QUOTA_CACHE_DATA = best
    return best


def startup_vbs_path() -> Path | None:
    if sys.platform != "win32":
        return None
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "WitchFumoPet.vbs"


def is_autostart_enabled() -> bool:
    p = startup_vbs_path()
    return bool(p and p.exists())


def set_autostart_enabled(enabled: bool) -> bool:
    p = startup_vbs_path()
    if p is None:
        return False
    try:
        import winreg
    except Exception:
        winreg = None
    try:
        launcher = Path(__file__).resolve().parent / "启动魔女Fumo桌宠.vbs"
        if enabled:
            p.parent.mkdir(parents=True, exist_ok=True)
            vbs = (
                'Set sh = CreateObject("WScript.Shell")\r\n'
                'Set fso = CreateObject("Scripting.FileSystemObject")\r\n'
                f'target = "{str(launcher)}"\r\n'
                'If fso.FileExists(target) Then\r\n'
                '    sh.Run "wscript.exe " & Chr(34) & target & Chr(34), 0, False\r\n'
                'End If\r\n'
            )
            p.write_bytes(vbs.encode("utf-16"))
            if winreg is not None:
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run",
                    0,
                    winreg.KEY_SET_VALUE,
                ) as key:
                    winreg.SetValueEx(key, "WitchFumoDesktopPet", 0, winreg.REG_SZ, f'wscript.exe "{launcher}"')
            return True
        if p.exists():
            p.unlink()
        if winreg is not None:
            try:
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run",
                    0,
                    winreg.KEY_SET_VALUE,
                ) as key:
                    winreg.DeleteValue(key, "WitchFumoDesktopPet")
            except OSError:
                pass
        return False
    except Exception:
        return is_autostart_enabled()


def acquire_single_instance_mutex() -> Any:
    if sys.platform != "win32":
        return None
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "Local\\WitchFumoDesktopPetSingleInstance")
    if kernel32.GetLastError() == 183:
        return False
    return handle


def is_antigravity_foreground(own_pid: int) -> bool:
    if sys.platform != "win32":
        return True
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False

        pid = wt.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) == own_pid:
            return True

        title_len = user32.GetWindowTextLengthW(hwnd)
        if title_len > 0:
            buf = ctypes.create_unicode_buffer(title_len + 1)
            user32.GetWindowTextW(hwnd, buf, title_len + 1)
            if "antigravity" in buf.value.lower():
                return True

        hproc = kernel32.OpenProcess(0x1000, False, int(pid.value))
        if hproc:
            try:
                size = wt.DWORD(512)
                path_buf = ctypes.create_unicode_buffer(512)
                if kernel32.QueryFullProcessImageNameW(hproc, 0, path_buf, ctypes.byref(size)):
                    if "antigravity" in Path(path_buf.value).name.lower():
                        return True
            finally:
                kernel32.CloseHandle(hproc)
    except Exception:
        return True
    return False


def read_json_safe(path: Path, fallback: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return dict(fallback)


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + f".tmp-{os.getpid()}")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def render_svg_icon(svg_path: Path, size: int = 64) -> QtGui.QIcon:
    pix = QtGui.QPixmap(size, size)
    pix.fill(QtCore.Qt.GlobalColor.transparent)
    if svg_path.exists():
        renderer = QtSvg.QSvgRenderer(str(svg_path))
        painter = QtGui.QPainter(pix)
        renderer.render(painter)
        painter.end()
    return QtGui.QIcon(pix)


def load_static_pixmap(path: Path, logical_px: int, dpr: float = 1.0) -> QtGui.QPixmap | None:
    """Load and HiDPI-scale a static transparent PNG sprite for accessory overlays."""
    if not path.exists():
        return None
    safe_dpr = max(1.0, dpr)
    phys_px = max(16, int(round(logical_px * safe_dpr)))
    with Image.open(path) as im:
        rgba = im.convert("RGBA")
        if rgba.size != (phys_px, phys_px):
            rgba = rgba.resize((phys_px, phys_px), Image.Resampling.LANCZOS)
        raw = rgba.tobytes("raw", "RGBA")
        qimg = QtGui.QImage(raw, phys_px, phys_px, phys_px * 4, QtGui.QImage.Format.Format_RGBA8888).copy()
        qimg.setDevicePixelRatio(safe_dpr)
        pix = QtGui.QPixmap.fromImage(qimg)
        pix.setDevicePixelRatio(safe_dpr)
        return pix


def load_animated_webp(
    path: Path, logical_px: int, dpr: float = 1.0
) -> tuple[list[QtGui.QPixmap], list[QtGui.QImage], list[int]]:
    pixmaps: list[QtGui.QPixmap] = []
    images: list[QtGui.QImage] = []
    durations: list[int] = []
    safe_dpr = max(1.0, dpr)
    phys_px = max(logical_px, int(round(logical_px * safe_dpr)))

    with Image.open(path) as im:
        n_frames = getattr(im, "n_frames", 1)
        for i in range(n_frames):
            im.seek(i)
            durations.append(max(24, int(im.info.get("duration", 68))))
            rgba = im.convert("RGBA")
            if rgba.size != (phys_px, phys_px):
                rgba = rgba.resize((phys_px, phys_px), Image.Resampling.LANCZOS)
            raw = rgba.tobytes("raw", "RGBA")
            qimg = QtGui.QImage(raw, phys_px, phys_px, phys_px * 4, QtGui.QImage.Format.Format_RGBA8888).copy()
            qimg.setDevicePixelRatio(safe_dpr)
            pix = QtGui.QPixmap.fromImage(qimg)
            pix.setDevicePixelRatio(safe_dpr)
            images.append(qimg)
            pixmaps.append(pix)
    return pixmaps, images, durations


def sync_live_native_themes(state: dict[str, Any], registry: dict[str, Any]) -> None:
    outfits = registry.get("outfits", [])
    base_outfit = next(
        (o for o in outfits if o.get("id") == registry.get("defaultOutfitId")),
        outfits[0] if outfits else None,
    )
    outfit = next((o for o in outfits if o.get("id") == state.get("outfitId")), base_outfit)
    if not outfit or not base_outfit:
        return

    pure = bool(state.get("pureMode", False))
    bgs = registry.get("backgrounds") or {}
    home_light = (bgs.get("home") or {}).get("src", "assets/backgrounds/home-2k.webp")
    home_dark = (bgs.get("home") or {}).get("darkSrc", "assets/backgrounds/home-2k-dark.webp")
    chat_light = (bgs.get("chat") or {}).get("src", "assets/backgrounds/chat-2k.webp")
    chat_dark = (bgs.get("chat") or {}).get("darkSrc", "assets/backgrounds/chat-2k-dark.webp")

    pairs = [
        ("witch-fumo-light.json", "witch-fumo-light", "light", home_light, chat_light, "assets/chat-column-stitch.svg"),
        ("witch-fumo-dark.json", "witch-fumo-dark", "dark", home_dark, chat_dark, "assets/chat-column-stitch-dark.svg"),
    ]
    for out_name, tid, mode, h_src, c_src, stitch_rel in pairs:
        base_pal = (base_outfit.get("palette") or {}).get(mode) or {}
        outfit_pal = (outfit.get("palette") or {}).get(mode) or {}
        merged_seeds = {**base_pal.get("seeds", {}), **outfit_pal.get("seeds", {})}
        merged_syntax = {**base_pal.get("syntax", {}), **outfit_pal.get("syntax", {})}
        theme_data: dict[str, Any] = {
            "id": tid,
            "label": "魔女 Fumo 主题",
            "mode": mode,
            "seeds": merged_seeds,
            "syntax": merged_syntax,
            "wallpapers": {},
        }
        if not pure:
            if h_src and (PLUGIN_ROOT / h_src).exists():
                theme_data["wallpapers"]["home"] = {"src": h_src, "rendering": "auto", "opacity": 1}
            if c_src and (PLUGIN_ROOT / c_src).exists():
                theme_data["wallpapers"]["chat"] = {"src": c_src, "rendering": "auto", "opacity": 1}
        if (PLUGIN_ROOT / stitch_rel).exists():
            theme_data["wallpapers"]["chatColumn"] = {
                "src": stitch_rel,
                "rendering": "auto",
                "opacity": 0.55 if pure else 0.90,
            }
        write_json_atomic(PLUGIN_ROOT / "themes" / out_name, theme_data)
