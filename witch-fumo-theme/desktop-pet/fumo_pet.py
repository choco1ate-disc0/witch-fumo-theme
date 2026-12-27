#!/usr/bin/env python3
"""Standalone Windows transparent topmost Fumo desktop pet & collapsible wardrobe.

Features:
  - Per-pixel transparent topmost overlay with pixel-accurate click-through & HiDPI clarity
  - 60fps smootherstep cross-dissolve across all expressions, eyeroll stages, and hat toggles
  - Second-order damped spring squish-and-bounce plush physics + click four-point star particles
  - Subtle studio contact shadow & mode-aware backlight glow for dimensional depth
  - Zero-lag async tactile plush & celesta WAV sound effects (mute toggle included)
  - Handcrafted double-stitched speech bubble with pointer tail & click-revealed quota pill
  - Shared config-driven registry (../outfits.json) and dual Light/Dark native theme sync
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import queue
import random
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image
from PySide6 import QtCore, QtGui, QtSvg, QtWidgets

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


def smootherstep(t: float) -> float:
    x = max(0.0, min(1.0, t))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


_LAST_SOUND_TS: dict[str, float] = {}


def play_sound_async(filename: str, enabled: bool) -> None:
    """Play local WAV asynchronously via native Windows audio with burst-glitch protection."""
    if not enabled or winsound is None:
        return
    now = time.monotonic()
    if now - _LAST_SOUND_TS.get(filename, 0.0) < 0.055:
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
        if enabled:
            launcher = Path(__file__).resolve().parent / "启动魔女Fumo桌宠.vbs"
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
            return True
        if p.exists():
            p.unlink()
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


def load_animated_webp(path: Path, logical_px: int, dpr: float = 1.0) -> tuple[list[QtGui.QPixmap], list[QtGui.QImage], list[int]]:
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
    base_outfit = next((o for o in outfits if o.get("id") == registry.get("defaultOutfitId")), outfits[0] if outfits else None)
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


class PlushSwitch(QtWidgets.QWidget):
    """Handcrafted pill toggle switch with label row for cohesive felt UI polish."""

    toggled = QtCore.Signal(bool)

    def __init__(self, text: str, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = False
        self._track_off = QtGui.QColor("#3A3158")
        self._track_on = QtGui.QColor("#949BF0")
        self._knob_col = QtGui.QColor("#FFFFFF")
        self._border_col = QtGui.QColor(205, 182, 228, 80)

        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(26)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.label = QtWidgets.QLabel(text, self)
        self.label.setObjectName("toggleLabel")
        lay.addWidget(self.label, 1)
        lay.addSpacing(46)

    def set_colors(self, track_off: str, track_on: str, border: str = "") -> None:
        self._track_off = QtGui.QColor(track_off)
        self._track_on = QtGui.QColor(track_on)
        if border:
            c = QtGui.QColor(border)
            if c.isValid():
                self._border_col = c
        self.update()

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool) -> None:
        val = bool(checked)
        if self._checked != val:
            self._checked = val
            self.update()

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self._checked = not self._checked
            self.update()
            self.toggled.emit(self._checked)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        tw, th = 36.0, 20.0
        tx = self.width() - tw - 1.0
        ty = (self.height() - th) / 2.0
        track = QtCore.QRectF(tx, ty, tw, th)

        painter.setBrush(self._track_on if self._checked else self._track_off)
        pen = QtGui.QPen(self._border_col, 1.0) if not self._checked else QtCore.Qt.PenStyle.NoPen
        painter.setPen(pen)
        painter.drawRoundedRect(track, th / 2.0, th / 2.0)

        r = 7.0
        kx = (tx + tw - r - 3.0) if self._checked else (tx + r + 3.0)
        ky = ty + th / 2.0
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(10, 6, 22, 48))
        painter.drawEllipse(QtCore.QPointF(kx, ky + 1.0), r, r)
        painter.setBrush(self._knob_col)
        painter.drawEllipse(QtCore.QPointF(kx, ky), r, r)


class WardrobePopup(QtWidgets.QFrame):
    """Handcrafted stitched-felt collapsible wardrobe drawer with outfit dropdown, quota & plush controls."""

    def __init__(self, pet: "FumoPetWindow") -> None:
        super().__init__(None)
        self.pet = pet
        self._outfit_menu_open = False
        self.setWindowFlags(
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.Tool
        )
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(334)

        self.fade_anim = QtCore.QPropertyAnimation(self, b"windowOpacity", self)
        self.fade_anim.setDuration(170)
        self.fade_anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        self.card = QtWidgets.QFrame(self)
        self.card.setObjectName("wardrobeCard")
        outer.addWidget(self.card)

        shadow = QtWidgets.QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 8)
        shadow.setColor(QtGui.QColor(10, 6, 24, 125))
        self.card.setGraphicsEffect(shadow)

        lay = QtWidgets.QVBoxLayout(self.card)
        lay.setContentsMargins(15, 14, 15, 14)
        lay.setSpacing(10)

        # Header with miniature icon
        hdr = QtWidgets.QHBoxLayout()
        hdr.setSpacing(8)
        icon_lbl = QtWidgets.QLabel()
        icon_lbl.setPixmap(render_svg_icon(LOGO_SVG_PATH, 44).pixmap(22, 22))
        title = QtWidgets.QLabel("魔女小衣橱")
        title.setObjectName("titleLabel")
        self.status_pill = QtWidgets.QLabel("星夜绒布")
        self.status_pill.setObjectName("statusPill")
        btn_close = QtWidgets.QPushButton("×")
        btn_close.setObjectName("closeBtn")
        btn_close.setFixedSize(26, 26)
        btn_close.clicked.connect(self.hide)
        hdr.addWidget(icon_lbl)
        hdr.addWidget(title)
        hdr.addWidget(self.status_pill)
        hdr.addStretch(1)
        hdr.addWidget(btn_close)
        lay.addLayout(hdr)

        # Section 1: Live Quota Card
        self.quota_card = QtWidgets.QFrame()
        self.quota_card.setObjectName("quotaCard")
        q_lay = QtWidgets.QVBoxLayout(self.quota_card)
        q_lay.setContentsMargins(12, 9, 12, 10)
        q_lay.setSpacing(6)

        q_hdr = QtWidgets.QHBoxLayout()
        self.lbl_quota_title = QtWidgets.QLabel("套餐剩余额度")
        self.lbl_quota_title.setObjectName("secLabel")
        self.lbl_quota_age = QtWidgets.QLabel("")
        self.lbl_quota_age.setObjectName("quotaMeta")
        btn_refresh_q = QtWidgets.QPushButton("刷新")
        btn_refresh_q.setObjectName("miniBtn")
        btn_refresh_q.clicked.connect(self.pet.refresh_quota_now)
        q_hdr.addWidget(self.lbl_quota_title)
        q_hdr.addStretch(1)
        q_hdr.addWidget(self.lbl_quota_age)
        q_hdr.addWidget(btn_refresh_q)
        q_lay.addLayout(q_hdr)

        self.quota_rows_box = QtWidgets.QVBoxLayout()
        self.quota_rows_box.setSpacing(6)
        q_lay.addLayout(self.quota_rows_box)
        lay.addWidget(self.quota_card)

        # Section 2: Styling & Appearance Card (Collapsible Outfit Dropdown + Segmented Pills + Size Slider)
        self.style_card = QtWidgets.QFrame()
        self.style_card.setObjectName("groupCard")
        s_lay = QtWidgets.QVBoxLayout(self.style_card)
        s_lay.setContentsMargins(12, 10, 12, 11)
        s_lay.setSpacing(9)

        outfit_hdr = QtWidgets.QHBoxLayout()
        outfit_hdr.addWidget(self._section_label("当前服饰"))
        outfit_hdr.addStretch(1)
        self.lbl_outfit_count = QtWidgets.QLabel("3 套可选")
        self.lbl_outfit_count.setObjectName("quotaMeta")
        outfit_hdr.addWidget(self.lbl_outfit_count)
        s_lay.addLayout(outfit_hdr)

        # Clickable compact outfit dropdown trigger
        self.btn_outfit_trigger = QtWidgets.QPushButton()
        self.btn_outfit_trigger.setObjectName("dropdownTrigger")
        self.btn_outfit_trigger.setFixedHeight(38)
        self.btn_outfit_trigger.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        trig_lay = QtWidgets.QHBoxLayout(self.btn_outfit_trigger)
        trig_lay.setContentsMargins(11, 0, 11, 0)
        trig_lay.setSpacing(8)
        self.outfit_dot = QtWidgets.QFrame()
        self.outfit_dot.setFixedSize(10, 10)
        self.outfit_dot.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_outfit_active = QtWidgets.QLabel("经典魔女")
        self.lbl_outfit_active.setObjectName("dropdownMain")
        self.lbl_outfit_active.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_outfit_sub = QtWidgets.QLabel("")
        self.lbl_outfit_sub.setObjectName("dropdownSub")
        self.lbl_outfit_sub.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_outfit_chevron = QtWidgets.QLabel("▾")
        self.lbl_outfit_chevron.setObjectName("dropdownChevron")
        self.lbl_outfit_chevron.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        trig_lay.addWidget(self.outfit_dot)
        trig_lay.addWidget(self.lbl_outfit_active)
        trig_lay.addWidget(self.lbl_outfit_sub, 1)
        trig_lay.addWidget(self.lbl_outfit_chevron)
        self.btn_outfit_trigger.clicked.connect(self._toggle_outfit_dropdown)
        s_lay.addWidget(self.btn_outfit_trigger)

        # Expandable dropdown tray (hidden by default until clicked)
        self.outfit_dropdown = QtWidgets.QFrame()
        self.outfit_dropdown.setObjectName("dropdownMenu")
        self.outfit_dropdown.setVisible(False)
        self.outfit_box = QtWidgets.QVBoxLayout(self.outfit_dropdown)
        self.outfit_box.setContentsMargins(5, 5, 5, 5)
        self.outfit_box.setSpacing(4)
        s_lay.addWidget(self.outfit_dropdown)

        # Segmented toggles inside unified pill tracks
        row_hat = QtWidgets.QHBoxLayout()
        self.hat_label = self._section_label("帽子开关")
        self.btn_hat_on = QtWidgets.QPushButton("戴帽")
        self.btn_hat_off = QtWidgets.QPushButton("摘帽")
        row_hat.addWidget(self.hat_label)
        row_hat.addStretch(1)
        row_hat.addWidget(self._wrap_segmented(self.btn_hat_on, self.btn_hat_off))
        self.btn_hat_on.clicked.connect(lambda: self.pet.update_shared_state(hatOn=True))
        self.btn_hat_off.clicked.connect(lambda: self.pet.update_shared_state(hatOn=False))
        s_lay.addLayout(row_hat)

        row_anim = QtWidgets.QHBoxLayout()
        row_anim.addWidget(self._section_label("动效预设"))
        row_anim.addStretch(1)
        self.btn_smooth = QtWidgets.QPushButton("Smooth")
        self.btn_stop = QtWidgets.QPushButton("定格")
        row_anim.addWidget(self._wrap_segmented(self.btn_smooth, self.btn_stop))
        self.btn_smooth.clicked.connect(lambda: self.pet.update_shared_state(animationPreset="smooth"))
        self.btn_stop.clicked.connect(lambda: self.pet.update_shared_state(animationPreset="stopmotion"))
        s_lay.addLayout(row_anim)

        row_mode = QtWidgets.QHBoxLayout()
        row_mode.addWidget(self._section_label("衣橱皮肤"))
        row_mode.addStretch(1)
        self.btn_dark = QtWidgets.QPushButton("深色")
        self.btn_light = QtWidgets.QPushButton("浅色")
        row_mode.addWidget(self._wrap_segmented(self.btn_dark, self.btn_light))
        self.btn_dark.clicked.connect(lambda: self.pet.update_shared_state(themeMode="dark"))
        self.btn_light.clicked.connect(lambda: self.pet.update_shared_state(themeMode="light"))
        s_lay.addLayout(row_mode)

        # Doll size slider
        row_sz = QtWidgets.QHBoxLayout()
        row_sz.addWidget(self._section_label("玩偶大小"))
        row_sz.addStretch(1)
        self.lbl_size = QtWidgets.QLabel("260px")
        self.lbl_size.setObjectName("quotaVal")
        row_sz.addWidget(self.lbl_size)
        s_lay.addLayout(row_sz)
        self.slider_size = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.slider_size.setRange(160, 380)
        self.slider_size.setSingleStep(10)
        self.slider_size.sliderReleased.connect(self._apply_size_slider)
        self.slider_size.valueChanged.connect(lambda v: self.lbl_size.setText(f"{v}px"))
        s_lay.addWidget(self.slider_size)

        lay.addWidget(self.style_card)

        # Section 3: Preferences Card with plush pill toggle switches
        self.prefs_card = QtWidgets.QFrame()
        self.prefs_card.setObjectName("groupCard")
        p_lay = QtWidgets.QVBoxLayout(self.prefs_card)
        p_lay.setContentsMargins(12, 8, 12, 8)
        p_lay.setSpacing(4)

        self.chk_pure = PlushSwitch("纯净模式（隐藏壁纸，保留配色）")
        self.chk_pure.toggled.connect(lambda c: self.pet.update_shared_state(pureMode=c))
        p_lay.addWidget(self.chk_pure)

        self.chk_sound = PlushSwitch("互动与切换音效")
        self.chk_sound.toggled.connect(self.pet.set_sound_enabled)
        p_lay.addWidget(self.chk_sound)

        self.chk_quota_pill = PlushSwitch("底部额度胶囊常驻显示")
        self.chk_quota_pill.toggled.connect(self.pet.set_pin_quota_pill)
        p_lay.addWidget(self.chk_quota_pill)

        self.chk_follow = PlushSwitch("仅 Antigravity 在前台时显示")
        self.chk_follow.toggled.connect(self.pet.set_follow_antigravity)
        p_lay.addWidget(self.chk_follow)

        self.chk_autostart = PlushSwitch("开机自启（打开反重力自动出现）")
        self.chk_autostart.toggled.connect(self.pet.set_autostart)
        p_lay.addWidget(self.chk_autostart)

        self.chk_lock = PlushSwitch("锁定玩偶位置（防止误拖）")
        self.chk_lock.toggled.connect(self.pet.set_lock_position)
        p_lay.addWidget(self.chk_lock)

        self._switches = [
            self.chk_pure,
            self.chk_sound,
            self.chk_quota_pill,
            self.chk_follow,
            self.chk_autostart,
            self.chk_lock,
        ]
        lay.addWidget(self.prefs_card)

        # Action row
        row_act = QtWidgets.QHBoxLayout()
        row_act.setSpacing(8)
        btn_hide = QtWidgets.QPushButton("纯净隐藏（进托盘）")
        btn_hide.setObjectName("actionBtn")
        btn_hide.setFixedHeight(32)
        btn_hide.clicked.connect(self.pet.hide_to_tray)
        btn_quit = QtWidgets.QPushButton("退出")
        btn_quit.setObjectName("dangerBtn")
        btn_quit.setFixedSize(64, 32)
        btn_quit.clicked.connect(QtWidgets.QApplication.quit)
        row_act.addWidget(btn_hide, 1)
        row_act.addWidget(btn_quit)
        lay.addLayout(row_act)

        tip = QtWidgets.QLabel("轻点听台词并弹出额度；快速连戳 4 次触发翻白眼彩蛋，按住可安静拖动。")
        tip.setObjectName("tipLabel")
        tip.setWordWrap(True)
        lay.addWidget(tip)

    def _wrap_segmented(self, btn_a: QtWidgets.QPushButton, btn_b: QtWidgets.QPushButton) -> QtWidgets.QFrame:
        track = QtWidgets.QFrame()
        track.setObjectName("segTrack")
        hl = QtWidgets.QHBoxLayout(track)
        hl.setContentsMargins(3, 3, 3, 3)
        hl.setSpacing(3)
        for b in (btn_a, btn_b):
            b.setObjectName("segBtn")
            b.setCheckable(True)
            b.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(25)
            hl.addWidget(b)
        return track

    def _toggle_outfit_dropdown(self) -> None:
        play_sound_async("ui-switch.wav", self.pet._sound_on())
        self._outfit_menu_open = not self._outfit_menu_open
        self.outfit_dropdown.setVisible(self._outfit_menu_open)
        self.lbl_outfit_chevron.setText("▴" if self._outfit_menu_open else "▾")
        self.adjustSize()
        self.pet._reposition_wardrobe()

    def _select_outfit(self, oid: str, outfit: dict[str, Any]) -> None:
        self._outfit_menu_open = False
        self.outfit_dropdown.setVisible(False)
        self.lbl_outfit_chevron.setText("▾")
        cur_hat = bool(self.pet.state.get("hatOn", True))
        self.pet.update_shared_state(
            outfitId=oid,
            hatOn=cur_hat if outfit.get("supportsHatToggle") else bool(outfit.get("defaultHatOn", False)),
        )
        self.adjustSize()
        self.pet._reposition_wardrobe()

    def show_animated(self) -> None:
        self._outfit_menu_open = False
        self.outfit_dropdown.setVisible(False)
        self.lbl_outfit_chevron.setText("▾")
        self.adjustSize()
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self.activateWindow()
        self.fade_anim.stop()
        self.fade_anim.setStartValue(0.0)
        self.fade_anim.setEndValue(1.0)
        self.fade_anim.start()

    def _section_label(self, text: str) -> QtWidgets.QLabel:
        lbl = QtWidgets.QLabel(text)
        lbl.setObjectName("secLabel")
        return lbl

    def _apply_size_slider(self) -> None:
        self.pet.set_doll_size(self.slider_size.value())

    def refresh_quota_section(self) -> None:
        dark = self.pet.state.get("themeMode", "dark") != "light"
        qdata = self.pet.quota_data
        plan = qdata.get("planName") or "套餐剩余额度"
        self.lbl_quota_title.setText(f"{plan}")
        self.lbl_quota_age.setText(format_age(float(qdata.get("updatedAtMs") or 0)))

        while self.quota_rows_box.count():
            item = self.quota_rows_box.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        models = qdata.get("models") or []
        if not models:
            empty = QtWidgets.QLabel("暂未读取到本地额度缓存")
            empty.setObjectName("quotaMeta")
            self.quota_rows_box.addWidget(empty)
            return

        track_bg = "#130F23" if dark else "#EAE2F2"
        for m in models:
            row_w = QtWidgets.QWidget()
            r_lay = QtWidgets.QVBoxLayout(row_w)
            r_lay.setContentsMargins(0, 0, 0, 0)
            r_lay.setSpacing(3)

            top = QtWidgets.QHBoxLayout()
            lbl_name = QtWidgets.QLabel(m["name"])
            lbl_name.setObjectName("quotaName")
            reset_txt = m.get("resetText") or ""
            lbl_val = QtWidgets.QLabel(f"{m['pct']}%  {reset_txt}".strip())
            lbl_val.setObjectName("quotaVal")
            top.addWidget(lbl_name)
            top.addStretch(1)
            top.addWidget(lbl_val)
            r_lay.addLayout(top)

            bar = QtWidgets.QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(int(m["pct"]))
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            col = quota_tone_hex(float(m["pct"]), dark)
            bar.setStyleSheet(f"""
                QProgressBar {{
                    background: {track_bg};
                    border: none;
                    border-radius: 3px;
                }}
                QProgressBar::chunk {{
                    background: {col};
                    border-radius: 3px;
                }}
            """)
            r_lay.addWidget(bar)
            self.quota_rows_box.addWidget(row_w)

    def refresh(self) -> None:
        state = self.pet.state
        prefs = self.pet.prefs
        dark = state.get("themeMode", "dark") != "light"
        cur_oid = state.get("outfitId", "classic-witch")
        if state.get("pureMode"):
            pill_label = "纯净模式"
        elif dark:
            pill_label = {"exotic-dancer": "夜色青金", "daily-academy": "星夜薰衣草"}.get(cur_oid, "星夜绒布")
        else:
            pill_label = {"exotic-dancer": "奶白 · 青金", "daily-academy": "奶白 · 薰衣草"}.get(cur_oid, "毛毡奶白")
        self.status_pill.setText(pill_label)
        self.apply_skin(dark)
        self.refresh_quota_section()

        while self.outfit_box.count():
            item = self.outfit_box.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        outfits = [o for o in self.pet.registry.get("outfits", []) if o.get("enabled", True)]
        self.lbl_outfit_count.setText(f"{len(outfits)} 套可选")
        cur_outfit = next((o for o in outfits if o["id"] == state.get("outfitId")), outfits[0] if outfits else None)
        if cur_outfit:
            self.lbl_outfit_active.setText(cur_outfit.get("name", cur_outfit["id"]))
            sub = cur_outfit.get("subtitle", "")
            self.lbl_outfit_sub.setText(f"· {sub}" if sub else "")
            dot_col = cur_outfit.get("badgeColor", "#5A5299")
            self.outfit_dot.setStyleSheet(f"background: {dot_col}; border-radius: 5px;")

        for outfit in outfits:
            oid = outfit["id"]
            active = oid == state.get("outfitId")
            item_btn = QtWidgets.QPushButton()
            item_btn.setObjectName("dropdownItem")
            item_btn.setCheckable(True)
            item_btn.setChecked(active)
            item_btn.setFixedHeight(34)
            item_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)

            il = QtWidgets.QHBoxLayout(item_btn)
            il.setContentsMargins(9, 0, 10, 0)
            il.setSpacing(8)
            dot = QtWidgets.QFrame()
            dot.setFixedSize(9, 9)
            dot_border = "border: 1.5px solid rgba(255, 255, 255, 0.88);" if active else "border: none;"
            dot.setStyleSheet(f"background: {outfit.get('badgeColor', '#5A5299')}; border-radius: 4.5px; {dot_border}")
            dot.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            name_lbl = QtWidgets.QLabel(outfit.get("name", oid))
            name_lbl.setObjectName("dropItemTitleActive" if active else "dropItemTitle")
            name_lbl.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            sub_lbl = QtWidgets.QLabel(outfit.get("subtitle", ""))
            sub_lbl.setObjectName("dropItemSubActive" if active else "dropItemSub")
            sub_lbl.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            mark = QtWidgets.QLabel("✓" if active else "")
            mark.setObjectName("dropItemTitleActive")
            mark.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            il.addWidget(dot)
            il.addWidget(name_lbl)
            il.addWidget(sub_lbl, 1)
            il.addWidget(mark)

            item_btn.clicked.connect(lambda _=False, target=oid, o=outfit: self._select_outfit(target, o))
            self.outfit_box.addWidget(item_btn)

        hat_ok = bool(cur_outfit.get("supportsHatToggle", True)) if cur_outfit else False
        self.hat_label.setText("帽子开关" if hat_ok else "帽子开关（无需）")
        self.btn_hat_on.setEnabled(hat_ok)
        self.btn_hat_off.setEnabled(hat_ok)
        self.btn_hat_on.setChecked(hat_ok and bool(state.get("hatOn", True)))
        self.btn_hat_off.setChecked(hat_ok and not bool(state.get("hatOn", True)))
        if hasattr(self.pet, "act_hat"):
            self.pet.act_hat.setEnabled(hat_ok)

        anim = state.get("animationPreset", "smooth")
        self.btn_smooth.setChecked(anim == "smooth")
        self.btn_stop.setChecked(anim == "stopmotion")

        self.btn_dark.setChecked(dark)
        self.btn_light.setChecked(not dark)

        sz = int(prefs.get("sizePx", 260))
        self.slider_size.blockSignals(True)
        self.slider_size.setValue(sz)
        self.slider_size.blockSignals(False)
        self.lbl_size.setText(f"{sz}px")

        self.chk_pure.setChecked(bool(state.get("pureMode", False)))
        self.chk_sound.setChecked(bool(prefs.get("soundEnabled", True)))
        self.chk_quota_pill.setChecked(bool(prefs.get("pinQuotaPill", False)))
        self.chk_follow.setChecked(bool(prefs.get("followAntigravity", False)))
        self.chk_autostart.setChecked(is_autostart_enabled())
        self.chk_lock.setChecked(bool(prefs.get("lockPosition", False)))

    def apply_skin(self, dark: bool) -> None:
        outfits = self.pet.registry.get("outfits", [])
        cur_outfit = next((o for o in outfits if o.get("id") == self.pet.state.get("outfitId")), outfits[0] if outfits else {})
        mode_key = "dark" if dark else "light"
        ui = ((cur_outfit.get("palette") or {}).get(mode_key) or {}).get("ui") or {}
        if dark:
            grad = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #272040, stop:0.55 #1E1833, stop:1 #171228)"
            card2 = "rgba(17, 13, 30, 0.72)"
            group_bg = "rgba(255, 255, 255, 0.038)"
            drop_bg = "#19142B"
            border = ui.get("border", "rgba(205, 182, 228, 0.30)")
            subtle_border = "rgba(210, 192, 236, 0.14)"
            ink, muted = "#F4F0FA", "#AFA2C6"
            accent = ui.get("accent", "#949BF0")
            accent_ink = ui.get("accentInk", "#130F21")
            track_bg = ui.get("segBg", "#171229")
            btn_bg = ui.get("cardActive", "#2B2347")
            btn_hover = "#392F5E"
            switch_off = ui.get("switchBg", "#393059")
            danger_bg, danger_ink = "rgba(92, 34, 62, 0.65)", "#F9B8CE"
        else:
            grad = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFDFB, stop:0.6 #FAF6F2, stop:1 #F4ECE4)"
            card2 = "rgba(255, 255, 255, 0.88)"
            group_bg = "rgba(255, 255, 255, 0.72)"
            drop_bg = "#FFFFFF"
            border = ui.get("border", "#D7C8E5")
            subtle_border = "rgba(154, 136, 188, 0.22)"
            ink, muted = "#261F33", "#645778"
            accent = ui.get("accent", "#4E5EC0")
            accent_ink = ui.get("accentInk", "#FAF8FC")
            track_bg = ui.get("segBg", "#EFE8F5")
            btn_bg = ui.get("cardActive", "#F4F0FA")
            btn_hover = ui.get("accentSoft", "#E6DEF2")
            switch_off = ui.get("switchBg", "#D9CEE8")
            danger_bg, danger_ink = "#FCEAF0", "#9E2A4F"

        for sw in self._switches:
            sw.set_colors(switch_off, accent, subtle_border)

        self.setStyleSheet(f"""
            QFrame#wardrobeCard {{
                background: {grad};
                border: 1.5px solid {border};
                border-radius: 20px;
            }}
            QFrame#quotaCard {{
                background: {card2};
                border: 1.2px dashed {border};
                border-radius: 14px;
            }}
            QFrame#groupCard {{
                background: {group_bg};
                border: 1px solid {subtle_border};
                border-radius: 14px;
            }}
            QFrame#segTrack {{
                background: {track_bg};
                border: 1px solid {subtle_border};
                border-radius: 10px;
            }}
            QFrame#dropdownMenu {{
                background: {drop_bg};
                border: 1.2px solid {border};
                border-radius: 12px;
            }}
            QLabel#titleLabel {{ color: {ink}; font-size: 14px; font-weight: 700; }}
            QLabel#statusPill {{
                color: {accent}; background: {btn_bg};
                border: 1px solid {subtle_border};
                border-radius: 9px; padding: 2px 9px; font-size: 10px; font-weight: 600;
            }}
            QLabel#secLabel {{ color: {ink}; font-size: 12px; font-weight: 600; }}
            QLabel#toggleLabel {{ color: {ink}; font-size: 11.5px; font-weight: 500; }}
            QLabel#quotaName {{ color: {ink}; font-size: 11px; font-weight: 600; }}
            QLabel#quotaVal {{ color: {muted}; font-size: 10.5px; font-weight: 600; }}
            QLabel#quotaMeta {{ color: {muted}; font-size: 10px; }}
            QLabel#tipLabel {{ color: {muted}; font-size: 10px; line-height: 1.45; }}
            QLabel#dropdownMain {{ color: {ink}; font-size: 12px; font-weight: 700; }}
            QLabel#dropdownSub {{ color: {muted}; font-size: 10.5px; }}
            QLabel#dropdownChevron {{ color: {accent}; font-size: 13px; font-weight: 700; }}
            QLabel#dropItemTitle {{ color: {ink}; font-size: 11.5px; font-weight: 600; }}
            QLabel#dropItemSub {{ color: {muted}; font-size: 10px; }}
            QLabel#dropItemTitleActive {{ color: {accent_ink}; font-size: 11.5px; font-weight: 700; }}
            QLabel#dropItemSubActive {{ color: {accent_ink}; font-size: 10px; }}
            QPushButton#dropdownTrigger {{
                border: 1.2px solid {border};
                background: {btn_bg};
                border-radius: 12px;
                text-align: left;
            }}
            QPushButton#dropdownTrigger:hover {{
                border-color: {accent};
                background: {btn_hover};
            }}
            QPushButton#dropdownItem {{
                border: none;
                background: transparent;
                border-radius: 9px;
                text-align: left;
            }}
            QPushButton#dropdownItem:hover {{
                background: {btn_hover};
            }}
            QPushButton#dropdownItem:checked {{
                background: {accent};
            }}
            QPushButton#closeBtn {{
                border: none; background: transparent; color: {muted};
                font-size: 17px; border-radius: 13px;
            }}
            QPushButton#closeBtn:hover {{ background: {btn_bg}; color: {ink}; }}
            QPushButton#miniBtn {{
                border: 1px solid {subtle_border}; background: {btn_bg}; color: {ink};
                border-radius: 8px; padding: 2px 8px; font-size: 10px; font-weight: 600;
            }}
            QPushButton#miniBtn:hover {{ background: {btn_hover}; border-color: {accent}; }}
            QPushButton#segBtn {{
                border: none; background: transparent; color: {muted};
                border-radius: 7px; padding: 0 11px; font-size: 11px; font-weight: 600;
            }}
            QPushButton#segBtn:hover {{ color: {ink}; background: {btn_hover}; }}
            QPushButton#segBtn:checked {{ background: {accent}; color: {accent_ink}; }}
            QPushButton#segBtn:disabled {{ color: {muted}; background: transparent; }}
            QPushButton#actionBtn {{
                border: 1px solid {border}; background: {btn_bg}; color: {ink};
                border-radius: 11px; padding: 5px 12px; font-size: 11.5px; font-weight: 600;
            }}
            QPushButton#actionBtn:hover {{ background: {btn_hover}; border-color: {accent}; }}
            QPushButton#dangerBtn {{
                border: 1px solid {subtle_border}; background: {danger_bg}; color: {danger_ink};
                border-radius: 11px; padding: 5px 8px; font-size: 11.5px; font-weight: 600;
            }}
            QPushButton#dangerBtn:hover {{ border-color: {danger_ink}; }}
            QSlider::groove:horizontal {{
                height: 6px; background: {track_bg}; border-radius: 3px;
            }}
            QSlider::sub-page:horizontal {{
                background: {accent}; border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                width: 16px; height: 16px; margin: -5px 0;
                border-radius: 8px; background: #FFFFFF;
                border: 2.5px solid {accent};
            }}
        """)


class FumoPetWindow(QtWidgets.QWidget):
    """Per-pixel transparent topmost floating Fumo plush doll with tactile physics, audio & quota HUD."""

    clipDecoded = QtCore.Signal(str, int, int, bool, float)
    quotaLoaded = QtCore.Signal(object)

    def __init__(self) -> None:
        super().__init__(None)
        self.own_pid = os.getpid()
        self.registry = read_json_safe(OUTFITS_PATH, {"outfits": []})
        self.state = read_json_safe(STATE_PATH, {
            "outfitId": "classic-witch",
            "hatOn": True,
            "animationPreset": "smooth",
            "pureMode": False,
            "themeMode": "dark",
        })
        self.prefs = read_json_safe(PET_PREFS_PATH, {
            "sizePx": 260,
            "x": None,
            "y": None,
            "followAntigravity": False,
            "lockPosition": False,
            "pinQuotaPill": False,
            "soundEnabled": True,
        })
        self.prefs.setdefault("pinQuotaPill", False)
        self.prefs.setdefault("soundEnabled", True)

        self.setWindowFlags(
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.Tool
        )
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        # Animation & async single-worker decode cache (zero UI thread decode stalls)
        self.anim_cache: dict[tuple[str, int], tuple[list[QtGui.QPixmap], list[QtGui.QImage], list[int]]] = {}
        self.raw_cache_lock = threading.Lock()
        self.raw_image_cache: dict[tuple[str, int], tuple[list[QtGui.QImage], list[int]]] = {}
        self._decode_queue: queue.PriorityQueue[tuple[int, int, str, int, float, int, bool, float]] = queue.PriorityQueue()
        self._decode_inflight: set[tuple[str, int]] = set()
        self._decode_seq = 0
        self._clip_req_gen = 0
        self._io_queue: queue.Queue[Any] = queue.Queue()
        self._quota_loading = False
        self._cursor_hand = False
        self._backdrop_cache_key: tuple[int, int, bool, str, int, float] | None = None
        self._backdrop_cache_pix: QtGui.QPixmap | None = None

        self.cur_pixmaps: list[QtGui.QPixmap] = []
        self.cur_images: list[QtGui.QImage] = []
        self.cur_durations: list[int] = [68]
        self.frame_idx = 0

        # 60fps smooth cross-dissolve state
        self.prev_pixmap: QtGui.QPixmap | None = None
        self.blend_start_ts = 0.0
        self.blend_duration_sec = 0.24
        self.blend_active = False

        # Second-order damped spring for volume-preserving plush squish & directional tilt
        self.squish_val = 0.0
        self.squish_vel = 0.0
        self.squish_target = 0.0
        self.tilt_deg = 0.0
        self.tilt_vel = 0.0
        self.tilt_target = 0.0
        self.last_fx_ts = time.monotonic()

        # Smooth hover transition for mini witch-hat button
        self.badge_hover_t = 0.0
        self.hovered = False

        # Click burst sparkles & expanding magic ripples
        self.sparkles: list[SparkleParticle] = []
        self.ripples: list[ClickRipple] = []

        # Reaction & combo tracking
        self.active_reaction: str | None = None
        self.reaction_label = ""
        self.reaction_is_egg = False
        self.reaction_start_ts = 0.0
        self.reaction_duration_sec = 1.85
        self.label_fade_out_start_ts = 0.0
        self.label_fade_out_text = ""
        self.label_fade_out_egg = False
        self.reaction_queue: list[str] = []
        self.last_line_by_reaction: dict[str, str] = {}
        self.recent_clicks: list[float] = []
        self.last_click_ts = 0.0
        self.hidden_by_user = False

        # Live quota state
        self.quota_data: dict[str, Any] = read_local_quota()
        self.quota_reveal_start_ts = 0.0
        self.quota_reveal_until_ts = 0.0

        # Drag state
        self.press_global: QtCore.QPoint | None = None
        self.press_local: QtCore.QPoint | None = None
        self.drag_offset: QtCore.QPoint | None = None
        self.dragging = False

        # Overlay rects
        self.hat_badge_icon = render_svg_icon(LOGO_SVG_PATH, 48).pixmap(28, 28)
        self.hat_badge_rect = QtCore.QRect()
        self.quota_pill_rect = QtCore.QRect()

        # Timers
        self.frame_timer = QtCore.QTimer(self)
        self.frame_timer.setSingleShot(True)
        self.frame_timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self.frame_timer.timeout.connect(self._advance_frame)

        self.fx_timer = QtCore.QTimer(self)
        self.fx_timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self.fx_timer.setInterval(16)
        self.fx_timer.timeout.connect(self._on_fx_tick)

        self.reaction_timer = QtCore.QTimer(self)
        self.reaction_timer.setSingleShot(True)
        self.reaction_timer.timeout.connect(self._end_reaction)

        self.follow_timer = QtCore.QTimer(self)
        self.follow_timer.setInterval(350)
        self.follow_timer.timeout.connect(self._check_foreground_follow)
        self.follow_timer.start()

        self.quota_timer = QtCore.QTimer(self)
        self.quota_timer.setInterval(15_000)
        self.quota_timer.timeout.connect(self.refresh_quota_now)
        self.quota_timer.start()

        self._last_state_mtime = STATE_PATH.stat().st_mtime if STATE_PATH.exists() else 0.0
        self._last_outfits_mtime = OUTFITS_PATH.stat().st_mtime if OUTFITS_PATH.exists() else 0.0
        self.state_sync_timer = QtCore.QTimer(self)
        self.state_sync_timer.setInterval(2000)
        self.state_sync_timer.timeout.connect(self._poll_external_state)
        self.state_sync_timer.start()

        self.clipDecoded.connect(self._on_clip_decoded)
        self.quotaLoaded.connect(self._on_quota_loaded)
        threading.Thread(target=self._decode_worker_loop, daemon=True).start()
        threading.Thread(target=self._io_worker_loop, daemon=True).start()

        self.wardrobe = WardrobePopup(self)
        self._init_tray()
        self._apply_window_geometry(initial=True)
        self._load_idle_animation(crossfade_sec=0.0, sync_first=True)
        self._update_tray_tooltip()
        QtCore.QTimer.singleShot(300, self._warm_current_reactions_async)

    def _sound_on(self) -> bool:
        return bool(self.prefs.get("soundEnabled", True))

    def _init_tray(self) -> None:
        self.tray = QtWidgets.QSystemTrayIcon(render_svg_icon(LOGO_SVG_PATH, 64), self)
        menu = QtWidgets.QMenu()

        act_toggle = menu.addAction("显示 / 隐藏玩偶")
        act_toggle.triggered.connect(self.toggle_visible_from_tray)
        act_wardrobe = menu.addAction("打开小衣橱与额度")
        act_wardrobe.triggered.connect(self.open_wardrobe)
        self.act_hat = menu.addAction("切换戴帽 / 摘帽")
        self.act_hat.triggered.connect(self._toggle_hat_if_supported)
        act_sound = menu.addAction("开启 / 静音互动音效")
        act_sound.triggered.connect(lambda: self.set_sound_enabled(not self._sound_on()))
        act_reset = menu.addAction("回到屏幕右下角")
        act_reset.triggered.connect(self.reset_position_bottom_right)
        menu.addSeparator()
        act_quit = menu.addAction("退出桌宠")
        act_quit.triggered.connect(QtWidgets.QApplication.quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason: QtWidgets.QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QtWidgets.QSystemTrayIcon.ActivationReason.Trigger,
            QtWidgets.QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.toggle_visible_from_tray()

    def _top_pad(self) -> int:
        return 48

    def _bottom_pad(self) -> int:
        return 38

    def _doll_size(self) -> int:
        return max(160, min(380, int(self.prefs.get("sizePx", 260))))

    def _dpr(self) -> float:
        screen = self.screen() or QtWidgets.QApplication.primaryScreen()
        return max(1.0, float(screen.devicePixelRatio())) if screen else 1.0

    def _apply_window_geometry(self, initial: bool = False) -> None:
        sz = self._doll_size()
        top_pad = self._top_pad()
        bot_pad = self._bottom_pad()
        w = max(sz + 32, 316)
        h = sz + top_pad + bot_pad
        self.setFixedSize(w, h)
        doll_right = (w + sz) // 2
        self.hat_badge_rect = QtCore.QRect(min(w - 40, doll_right - 20), top_pad + 8, 34, 34)
        pill_w = min(w - 20, 190)
        self.quota_pill_rect = QtCore.QRect((w - pill_w) // 2, h - 32, pill_w, 26)

        if initial:
            px = self.prefs.get("x")
            py = self.prefs.get("y")
            if isinstance(px, int) and isinstance(py, int):
                self.move(px, py)
            else:
                self.reset_position_bottom_right(save=False)

    def reset_position_bottom_right(self, save: bool = True) -> None:
        screen = QtWidgets.QApplication.primaryScreen().availableGeometry()
        x = screen.right() - self.width() - 28
        y = screen.bottom() - self.height() - 48
        self.move(x, y)
        if save:
            self.prefs["x"], self.prefs["y"] = x, y
            write_json_atomic(PET_PREFS_PATH, self.prefs)
        self.hidden_by_user = False
        self.show()
        self.raise_()

    def _update_tray_tooltip(self) -> None:
        summary = self._quota_compact_parts()
        if summary:
            txt = " · ".join(f"{lbl} {pct}%" for lbl, pct in summary)
            self.tray.setToolTip(f"经典魔女 Fumo | {txt}")
        else:
            self.tray.setToolTip("经典魔女 Fumo 悬浮玩偶")

    def _quota_compact_parts(self) -> list[tuple[str, int]]:
        models = self.quota_data.get("models") or []
        gem_5h = next((m for m in models if "gemini" in m["group"].lower() and m["window"] == "5h"), None)
        gem_wk = next((m for m in models if "gemini" in m["group"].lower() and m["window"] == "weekly"), None)
        parts: list[tuple[str, int]] = []
        if gem_5h:
            parts.append(("5h", int(gem_5h["pct"])))
        if gem_wk:
            parts.append(("周", int(gem_wk["pct"])))
        if not parts and models:
            for m in models[:2]:
                parts.append((m["window"], int(m["pct"])))
        return parts

    def refresh_quota_now(self) -> None:
        if self._quota_loading:
            return
        self._quota_loading = True

        def worker() -> None:
            data = read_local_quota()
            self.quotaLoaded.emit(data)

        threading.Thread(target=worker, daemon=True).start()

    def _on_quota_loaded(self, data: Any) -> None:
        self._quota_loading = False
        if isinstance(data, dict):
            self.quota_data = data
        self._update_tray_tooltip()
        if self.wardrobe.isVisible():
            self.wardrobe.refresh_quota_section()
        if self.isVisible() and self._quota_pill_opacity(time.monotonic()) > 0.01:
            self.update()

    def _io_worker_loop(self) -> None:
        while True:
            task = self._io_queue.get()
            if task is None:
                return
            try:
                task()
            except Exception:
                pass

    def _decode_worker_loop(self) -> None:
        while True:
            prio, _seq, rel_path, sz, dpr, req_gen, reset_frame, crossfade_sec = self._decode_queue.get()
            key = (rel_path, sz)
            try:
                if key not in self.anim_cache:
                    with self.raw_cache_lock:
                        already = key in self.raw_image_cache
                    if not already:
                        abs_p = PLUGIN_ROOT / rel_path
                        if abs_p.exists():
                            phys_px = max(sz, int(round(sz * max(1.0, dpr))))
                            imgs: list[QtGui.QImage] = []
                            durs: list[int] = []
                            with Image.open(abs_p) as im:
                                n_frames = getattr(im, "n_frames", 1)
                                for i in range(n_frames):
                                    im.seek(i)
                                    durs.append(max(24, int(im.info.get("duration", 68))))
                                    rgba = im.convert("RGBA")
                                    if rgba.size != (phys_px, phys_px):
                                        rgba = rgba.resize((phys_px, phys_px), Image.Resampling.LANCZOS)
                                    raw = rgba.tobytes("raw", "RGBA")
                                    qim = QtGui.QImage(
                                        raw, phys_px, phys_px, phys_px * 4, QtGui.QImage.Format.Format_RGBA8888
                                    ).copy()
                                    qim.setDevicePixelRatio(max(1.0, dpr))
                                    imgs.append(qim)
                                    # Yield GIL briefly during background warmups so UI paint stays 60fps smooth
                                    if prio > 0:
                                        time.sleep(0.002)
                            with self.raw_cache_lock:
                                self.raw_image_cache[key] = (imgs, durs)
                if prio == 0:
                    self.clipDecoded.emit(rel_path, sz, req_gen, reset_frame, crossfade_sec)
            except Exception:
                pass
            finally:
                with self.raw_cache_lock:
                    self._decode_inflight.discard(key)

    def _ensure_fx_loop(self) -> None:
        if not self.fx_timer.isActive():
            self.last_fx_ts = time.monotonic()
            self.fx_timer.start()

    def _spawn_click_sparkles(self, origin: QtCore.QPoint, is_egg: bool = False, intensity: int = 1) -> None:
        now = time.monotonic()
        if is_egg:
            palette = [QtGui.QColor("#F79CB8"), QtGui.QColor("#CFA4F2"), QtGui.QColor("#FFBED4")]
            count = 12
            ring_col = QtGui.QColor("#F59AB4")
            max_r = 46.0
        else:
            palette = [QtGui.QColor("#F6D68E"), QtGui.QColor("#CDB8FF"), QtGui.QColor("#8FE0D6"), QtGui.QColor("#F9AFC8")]
            count = min(13, 8 + intensity * 2)
            ring_col = QtGui.QColor("#DCC4FF") if intensity >= 2 else QtGui.QColor("#F2D28B")
            max_r = 30.0 + intensity * 7.0

        self.ripples.append(
            ClickRipple(
                x=float(origin.x()),
                y=float(origin.y()),
                born=now,
                life=0.38 if not is_egg else 0.48,
                max_radius=max_r,
                color=ring_col,
                double_ring=(is_egg or intensity >= 2),
            )
        )

        for i in range(count):
            ang = (2.0 * math.pi * i / count) + random.uniform(-0.32, 0.32)
            spd = random.uniform(42.0, 96.0 + intensity * 16.0)
            is_dot = (i % 3 == 2)
            self.sparkles.append(
                SparkleParticle(
                    x=float(origin.x()) + random.uniform(-4.0, 4.0),
                    y=float(origin.y()) + random.uniform(-4.0, 4.0),
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - random.uniform(28.0, 56.0),
                    size=random.uniform(3.0, 5.2) if is_dot else random.uniform(6.0, 11.2),
                    born=now,
                    life=random.uniform(0.45, 0.72),
                    color=random.choice(palette),
                    kind="dot" if is_dot else "star",
                )
            )
        self._ensure_fx_loop()

    def _start_crossfade(self, duration_sec: float) -> None:
        if duration_sec <= 0.0 or not self.cur_pixmaps:
            self.blend_active = False
            self.prev_pixmap = None
            return
        self.prev_pixmap = self.cur_pixmaps[self.frame_idx % len(self.cur_pixmaps)]
        self.blend_start_ts = time.monotonic()
        self.blend_duration_sec = duration_sec
        self.blend_active = True
        self._ensure_fx_loop()

    def _on_fx_tick(self) -> None:
        now = time.monotonic()
        dt = min(0.05, max(0.004, now - self.last_fx_ts))
        self.last_fx_ts = now
        still_need = False

        # 1. Cross-dissolve progress
        if self.blend_active:
            if now - self.blend_start_ts >= self.blend_duration_sec:
                self.blend_active = False
                self.prev_pixmap = None
            else:
                still_need = True

        # 2. Snappy underdamped jelly-plush spring (squash/stretch + directional poke tilt)
        k_spring = 350.0
        c_damp = 11.4
        acc = -k_spring * (self.squish_val - self.squish_target) - c_damp * self.squish_vel
        self.squish_vel += acc * dt
        self.squish_val += self.squish_vel * dt
        if abs(self.squish_val - self.squish_target) > 0.002 or abs(self.squish_vel) > 0.01:
            still_need = True
        else:
            self.squish_val = self.squish_target
            self.squish_vel = 0.0

        k_tilt = 280.0
        c_tilt = 11.0
        t_acc = -k_tilt * (self.tilt_deg - self.tilt_target) - c_tilt * self.tilt_vel
        self.tilt_vel += t_acc * dt
        self.tilt_deg += self.tilt_vel * dt
        if abs(self.tilt_deg - self.tilt_target) > 0.04 or abs(self.tilt_vel) > 0.1:
            still_need = True
        else:
            self.tilt_deg = self.tilt_target
            self.tilt_vel = 0.0

        # 3. Smooth hover fade on mini witch-hat badge
        target_hover = 1.0 if (self.hovered or self.wardrobe.isVisible()) else 0.0
        if abs(self.badge_hover_t - target_hover) > 0.01:
            step = dt * 6.5
            if self.badge_hover_t < target_hover:
                self.badge_hover_t = min(target_hover, self.badge_hover_t + step)
            else:
                self.badge_hover_t = max(target_hover, self.badge_hover_t - step)
            still_need = True
        else:
            self.badge_hover_t = target_hover

        # 4. Sparkle particles & expanding click ripples
        if self.sparkles:
            alive: list[SparkleParticle] = []
            for p in self.sparkles:
                if now - p.born < p.life:
                    p.x += p.vx * dt
                    p.y += p.vy * dt
                    p.vx *= 0.92
                    p.vy = p.vy * 0.92 - 18.0 * dt
                    alive.append(p)
            self.sparkles = alive
            if self.sparkles:
                still_need = True

        if self.ripples:
            self.ripples = [r for r in self.ripples if now - r.born < r.life]
            if self.ripples:
                still_need = True

        if self.active_reaction:
            still_need = True

        if self.label_fade_out_text:
            if now - self.label_fade_out_start_ts >= 0.24:
                self.label_fade_out_text = ""
            else:
                still_need = True

        if not self.prefs.get("pinQuotaPill", False) and self.quota_reveal_until_ts > 0.0:
            if now >= self.quota_reveal_until_ts + 0.34:
                self.quota_reveal_until_ts = 0.0
            else:
                still_need = True

        self.update()
        if not still_need:
            self.fx_timer.stop()

    def _current_variant_dict(self) -> dict[str, Any]:
        outfits = self.registry.get("outfits", [])
        outfit = next((o for o in outfits if o.get("id") == self.state.get("outfitId")), outfits[0] if outfits else {})
        variants = outfit.get("variants", {})
        if outfit.get("supportsHatToggle"):
            vkey = "hat_on" if self.state.get("hatOn", True) else "hat_off"
            if vkey in variants:
                return variants[vkey]
        return variants.get("hat_on") or next(iter(variants.values()), {})

    def _promote_cached_animation(self, rel_path: str, sz: int) -> tuple[list[QtGui.QPixmap], list[QtGui.QImage], list[int]] | None:
        key = (rel_path, sz)
        if key in self.anim_cache:
            return self.anim_cache[key]
        with self.raw_cache_lock:
            predecoded = self.raw_image_cache.pop(key, None)
        if predecoded is not None:
            imgs, durs = predecoded
            pixs = []
            for im in imgs:
                px = QtGui.QPixmap.fromImage(im)
                px.setDevicePixelRatio(im.devicePixelRatio())
                pixs.append(px)
            if len(self.anim_cache) >= 28:
                self.anim_cache.pop(next(iter(self.anim_cache)))
            self.anim_cache[key] = (pixs, imgs, durs)
            return self.anim_cache[key]
        return None

    def _enqueue_decode(self, rel_path: str, prio: int, req_gen: int = 0, reset_frame: bool = True, crossfade_sec: float = 0.22) -> None:
        sz = self._doll_size()
        key = (rel_path, sz)
        if key in self.anim_cache:
            return
        with self.raw_cache_lock:
            if key in self.raw_image_cache:
                if prio == 0:
                    self.clipDecoded.emit(rel_path, sz, req_gen, reset_frame, crossfade_sec)
                return
            if prio > 0 and key in self._decode_inflight:
                return
            self._decode_inflight.add(key)
        self._decode_seq += 1
        self._decode_queue.put((prio, self._decode_seq, rel_path, sz, self._dpr(), req_gen, reset_frame, crossfade_sec))

    def _on_clip_decoded(self, rel_path: str, sz: int, req_gen: int, reset_frame: bool, crossfade_sec: float) -> None:
        if req_gen != self._clip_req_gen or sz != self._doll_size():
            return
        loaded = self._promote_cached_animation(rel_path, sz)
        if not loaded:
            return
        pixs, imgs, durs = loaded
        if not pixs:
            return
        if crossfade_sec > 0.0 and self.cur_pixmaps:
            self._start_crossfade(crossfade_sec)
        self.cur_pixmaps = pixs
        self.cur_images = imgs
        self.cur_durations = durs
        if reset_frame or self.frame_idx >= len(pixs):
            self.frame_idx = 0
        self.update()
        if self.isVisible():
            self.frame_timer.start(self.cur_durations[self.frame_idx])

    def _warm_current_reactions_async(self) -> None:
        variant = self._current_variant_dict()
        reactions = variant.get("overlay", {}).get("reactions", {})
        for r in reactions.values():
            rel = r.get("src", "")
            if rel:
                self._enqueue_decode(rel, prio=1)
        # Also gently warm idle clips for other enabled outfits so switching outfits is instant
        preset = "stopmotion" if self.state.get("animationPreset") == "stopmotion" else "smooth"
        for outfit in self.registry.get("outfits", []):
            if not outfit.get("enabled", True):
                continue
            for v in (outfit.get("variants") or {}).values():
                idle_rel = (v.get("overlay") or {}).get(preset, "")
                if idle_rel:
                    self._enqueue_decode(idle_rel, prio=2)

    def _play_clip(self, rel_path: str, reset_frame: bool = True, crossfade_sec: float = 0.22, sync_first: bool = False) -> None:
        sz = self._doll_size()
        self._clip_req_gen += 1
        req_gen = self._clip_req_gen
        loaded = self._promote_cached_animation(rel_path, sz)
        if loaded is None and sync_first:
            abs_p = PLUGIN_ROOT / rel_path
            if abs_p.exists():
                loaded = load_animated_webp(abs_p, sz, dpr=self._dpr())
                self.anim_cache[(rel_path, sz)] = loaded
        if loaded is None:
            self._enqueue_decode(rel_path, prio=0, req_gen=req_gen, reset_frame=reset_frame, crossfade_sec=crossfade_sec)
            return
        pixs, imgs, durs = loaded
        if not pixs:
            return
        if crossfade_sec > 0.0 and self.cur_pixmaps:
            self._start_crossfade(crossfade_sec)
        self.cur_pixmaps = pixs
        self.cur_images = imgs
        self.cur_durations = durs
        if reset_frame or self.frame_idx >= len(pixs):
            self.frame_idx = 0
        self.update()
        if self.isVisible():
            self.frame_timer.start(self.cur_durations[self.frame_idx])

    def _load_idle_animation(self, keep_phase: bool = False, crossfade_sec: float = 0.30, sync_first: bool = False) -> None:
        variant = self._current_variant_dict()
        preset = "stopmotion" if self.state.get("animationPreset") == "stopmotion" else "smooth"
        rel = variant.get("overlay", {}).get(preset, "")
        if rel:
            self._play_clip(rel, reset_frame=not keep_phase, crossfade_sec=crossfade_sec, sync_first=sync_first)

    def _advance_frame(self) -> None:
        if not self.cur_pixmaps:
            return
        prev_idx = self.frame_idx
        next_idx = (self.frame_idx + 1) % len(self.cur_pixmaps)
        if self.active_reaction == "eyeroll" and prev_idx == 4 and next_idx == 5:
            self._start_crossfade(0.16)
        self.frame_idx = next_idx
        self.update()
        self.frame_timer.start(self.cur_durations[self.frame_idx])

    def _next_reaction(self) -> str:
        if not self.reaction_queue:
            self.reaction_queue = list(REGULAR_REACTIONS)
            random.shuffle(self.reaction_queue)
        return self.reaction_queue.pop()

    def _pick_dialogue(self, key: str, fallback: str) -> str:
        pool = REACTION_DIALOGUES.get(key) or [fallback]
        if len(pool) == 1:
            return pool[0]
        last = self.last_line_by_reaction.get(key)
        choices = [line for line in pool if line != last]
        chosen = random.choice(choices)
        self.last_line_by_reaction[key] = chosen
        return chosen

    def _reveal_quota_pill(self) -> None:
        now = time.monotonic()
        if self.quota_reveal_until_ts <= now:
            self.quota_reveal_start_ts = now
        self.quota_reveal_until_ts = now + QUOTA_REVEAL_SEC
        self._ensure_fx_loop()
        self.refresh_quota_now()

    def _quota_pill_opacity(self, now: float) -> float:
        if not self._quota_compact_parts():
            return 0.0
        if self.prefs.get("pinQuotaPill", False):
            return 0.96 if (self.hovered or self.wardrobe.isVisible()) else 0.88
        if self.quota_reveal_until_ts <= 0.0:
            return 0.0
        if now <= self.quota_reveal_until_ts:
            fade_in = smootherstep((now - self.quota_reveal_start_ts) / 0.20)
            return 0.96 * fade_in
        fade_out = 1.0 - smootherstep((now - self.quota_reveal_until_ts) / 0.34)
        return 0.96 * max(0.0, fade_out)

    def _apply_poke_impulse(self, click_pos: QtCore.QPoint | None, intensity: int = 1) -> None:
        """Apply lively volume-preserving plush rebound & directional tilt away from click side."""
        self.squish_target = 0.0
        self.tilt_target = 0.0
        boost = 1.0 + 0.24 * min(3, max(0, intensity - 1))

        if click_pos is not None:
            cx = self.width() * 0.5
            norm_x = max(-1.0, min(1.0, (click_pos.x() - cx) / max(40.0, self._doll_size() * 0.36)))
            head_y = self._top_pad() + self._doll_size() * 0.42
            is_head_pat = click_pos.y() < head_y
            # Poking left cheek nudges doll rightward; poking right nudges leftward
            tilt_kick = -norm_x * 68.0 * boost
            if abs(tilt_kick) < 16.0:
                tilt_kick = random.choice((-26.0, 26.0)) * boost
            self.tilt_vel += tilt_kick
            self.squish_vel = -(7.6 if is_head_pat else 6.4) * boost
        else:
            self.squish_vel = -6.8 * boost
            self.tilt_vel += random.choice((-32.0, 32.0)) * boost
        self._ensure_fx_loop()

    def _trigger_reaction(self, key: str, is_egg: bool = False, click_pos: QtCore.QPoint | None = None) -> None:
        variant = self._current_variant_dict()
        r_cfg = variant.get("overlay", {}).get("reactions", {}).get(key)
        if not r_cfg:
            return
        self.label_fade_out_text = ""
        self.active_reaction = key
        self.reaction_is_egg = is_egg
        self.reaction_label = self._pick_dialogue(key, r_cfg.get("label", key))
        self.reaction_start_ts = time.monotonic()

        dur_ms = max(2100, int(r_cfg.get("durationMs", 1800))) if is_egg else max(1850, int(r_cfg.get("durationMs", 1450)))
        self.reaction_duration_sec = dur_ms / 1000.0

        play_sound_async(f"poke-{key}.wav", self._sound_on())
        origin = click_pos or QtCore.QPoint(self.width() // 2, self._top_pad() + self._doll_size() // 2)
        self._spawn_click_sparkles(origin, is_egg=is_egg, intensity=3 if is_egg else 1)

        rel = r_cfg.get("src", "")
        if rel:
            self._play_clip(rel, reset_frame=True, crossfade_sec=0.16 if is_egg else 0.22)

        self._ensure_fx_loop()
        self.reaction_timer.start(dur_ms)

    def _end_reaction(self) -> None:
        if self.reaction_label:
            self.label_fade_out_text = self.reaction_label
            self.label_fade_out_egg = self.reaction_is_egg
            self.label_fade_out_start_ts = time.monotonic()
        self.active_reaction = None
        self.reaction_label = ""
        self.reaction_is_egg = False
        self._load_idle_animation(keep_phase=False, crossfade_sec=0.34)
        self._ensure_fx_loop()

    def _handle_poke(self, click_pos: QtCore.QPoint | None = None) -> None:
        now = time.monotonic()
        if now - self.last_click_ts < MIN_CLICK_GAP_SEC:
            return
        self.last_click_ts = now
        self._reveal_quota_pill()

        self.recent_clicks = [t for t in self.recent_clicks if now - t <= COMBO_WINDOW_SEC]
        self.recent_clicks.append(now)
        combo_count = len(self.recent_clicks)

        self._apply_poke_impulse(click_pos, intensity=combo_count)

        if combo_count >= COMBO_THRESHOLD:
            self.recent_clicks.clear()
            self._trigger_reaction("eyeroll", is_egg=True, click_pos=click_pos)
            return

        if self.active_reaction:
            # Escalating rising chime + double ripple + big sparkle burst on rapid pokes #2 and #3!
            sfx = "combo-3.wav" if combo_count >= 3 else "combo-2.wav"
            play_sound_async(sfx, self._sound_on())
            origin = click_pos or QtCore.QPoint(self.width() // 2, self._top_pad() + self._doll_size() // 2)
            self._spawn_click_sparkles(origin, is_egg=False, intensity=combo_count)
            return

        self._trigger_reaction(self._next_reaction(), is_egg=False, click_pos=click_pos)

    def _hit_doll_pixel(self, pos: QtCore.QPoint) -> bool:
        if not self.cur_images:
            return True
        img = self.cur_images[self.frame_idx % len(self.cur_images)]
        dpr = max(1.0, float(img.devicePixelRatio()))
        logical_w = int(round(img.width() / dpr))
        ox = (self.width() - logical_w) // 2
        oy = self._top_pad() + 2
        ix = int(round((pos.x() - ox) * dpr))
        iy = int(round((pos.y() - oy) * dpr))
        if 0 <= ix < img.width() and 0 <= iy < img.height():
            return QtGui.qAlpha(img.pixel(ix, iy)) >= 16
        return False

    def _hit_quota_pill(self, pos: QtCore.QPoint) -> bool:
        return self._quota_pill_opacity(time.monotonic()) > 0.15 and self.quota_pill_rect.contains(pos)

    def _reposition_wardrobe(self) -> None:
        """Silently reposition the open wardrobe beside the doll (zero sound, zero fade restart)."""
        screen = QtWidgets.QApplication.primaryScreen().availableGeometry()
        w_w = self.wardrobe.width()
        w_h = max(self.wardrobe.height(), self.wardrobe.sizeHint().height())
        wx = self.x() - w_w - 6
        if wx < screen.left() + 8:
            wx = self.x() + self.width() + 6
        wy = max(screen.top() + 8, min(self.y(), screen.bottom() - w_h - 12))
        self.wardrobe.move(wx, wy)

    def open_wardrobe(self) -> None:
        play_sound_async("ui-switch.wav", self._sound_on())
        if OUTFITS_PATH.exists():
            o_mtime = OUTFITS_PATH.stat().st_mtime
            if o_mtime > self._last_outfits_mtime:
                self._last_outfits_mtime = o_mtime
                self.registry = read_json_safe(OUTFITS_PATH, self.registry)
        self.wardrobe.refresh()
        self.wardrobe.adjustSize()
        self._reposition_wardrobe()
        self.wardrobe.show_animated()
        self._ensure_fx_loop()
        self.refresh_quota_now()

    def toggle_wardrobe(self) -> None:
        if self.wardrobe.isVisible():
            play_sound_async("ui-switch.wav", self._sound_on())
            self.wardrobe.hide()
            self._ensure_fx_loop()
        else:
            self.open_wardrobe()

    def hide_to_tray(self) -> None:
        self.hidden_by_user = True
        self.wardrobe.hide()
        self.hide()
        self.tray.showMessage(
            "经典魔女 Fumo 已隐藏",
            "点击右下角托盘魔女帽图标可随时呼出。",
            QtWidgets.QSystemTrayIcon.MessageIcon.Information,
            2200,
        )

    def toggle_visible_from_tray(self) -> None:
        if self.isVisible():
            self.hide_to_tray()
        else:
            self.hidden_by_user = False
            self.show()
            self.raise_()

    def _toggle_hat_if_supported(self) -> None:
        outfits = self.registry.get("outfits", [])
        outfit = next((o for o in outfits if o.get("id") == self.state.get("outfitId")), None)
        if outfit and outfit.get("supportsHatToggle"):
            self.update_shared_state(hatOn=not bool(self.state.get("hatOn", True)))

    def _poll_external_state(self) -> None:
        s_mtime = STATE_PATH.stat().st_mtime if STATE_PATH.exists() else 0.0
        o_mtime = OUTFITS_PATH.stat().st_mtime if OUTFITS_PATH.exists() else 0.0
        if s_mtime <= self._last_state_mtime and o_mtime <= self._last_outfits_mtime:
            return
        self._last_state_mtime = s_mtime
        self._last_outfits_mtime = o_mtime
        latest_reg = read_json_safe(OUTFITS_PATH, self.registry)
        latest = read_json_safe(STATE_PATH, self.state)
        if latest != self.state or latest_reg != self.registry:
            self.registry = latest_reg
            self.state = latest
            if self.active_reaction:
                self.reaction_timer.stop()
                self.active_reaction = None
                self.reaction_label = ""
            self._load_idle_animation(keep_phase=True, crossfade_sec=0.26)
            self.wardrobe.refresh()
            if self.wardrobe.isVisible():
                self.wardrobe.adjustSize()
            self.update()
            QtCore.QTimer.singleShot(200, self._warm_current_reactions_async)

    def update_shared_state(self, **patch: Any) -> None:
        play_sound_async("ui-switch.wav", self._sound_on())
        self.state.update(patch)
        state_snap = dict(self.state)
        reg_snap = self.registry

        def persist() -> None:
            write_json_atomic(STATE_PATH, state_snap)
            if STATE_PATH.exists():
                self._last_state_mtime = STATE_PATH.stat().st_mtime
            sync_live_native_themes(state_snap, reg_snap)

        self._io_queue.put(persist)

        if self.active_reaction:
            self.reaction_timer.stop()
            self.active_reaction = None
            self.reaction_label = ""
        self._load_idle_animation(keep_phase=True, crossfade_sec=0.26)
        if self.wardrobe.isVisible():
            self.wardrobe.refresh()
        self.update()
        QtCore.QTimer.singleShot(150, self._warm_current_reactions_async)

    def set_doll_size(self, sz: int) -> None:
        old_center_x = self.x() + self.width() // 2
        old_bottom_y = self.y() + self.height()
        self.prefs["sizePx"] = max(160, min(380, int(sz)))
        self.anim_cache.clear()
        with self.raw_cache_lock:
            self.raw_image_cache.clear()
        self._backdrop_cache_key = None
        self._apply_window_geometry(initial=False)
        nx = old_center_x - self.width() // 2
        ny = old_bottom_y - self.height()
        self.move(nx, ny)
        self.prefs["x"], self.prefs["y"] = nx, ny
        prefs_snap = dict(self.prefs)
        self._io_queue.put(lambda: write_json_atomic(PET_PREFS_PATH, prefs_snap))
        self._load_idle_animation(keep_phase=True, crossfade_sec=0.0)
        QtCore.QTimer.singleShot(150, self._warm_current_reactions_async)

    def set_sound_enabled(self, enabled: bool) -> None:
        self.prefs["soundEnabled"] = bool(enabled)
        write_json_atomic(PET_PREFS_PATH, self.prefs)
        if enabled:
            play_sound_async("ui-switch.wav", True)
        if self.wardrobe.isVisible():
            self.wardrobe.refresh()

    def set_pin_quota_pill(self, pinned: bool) -> None:
        self.prefs["pinQuotaPill"] = bool(pinned)
        write_json_atomic(PET_PREFS_PATH, self.prefs)
        self.update()

    def set_follow_antigravity(self, enabled: bool) -> None:
        self.prefs["followAntigravity"] = bool(enabled)
        prefs_snap = dict(self.prefs)
        self._io_queue.put(lambda: write_json_atomic(PET_PREFS_PATH, prefs_snap))
        self._check_foreground_follow()

    def set_autostart(self, enabled: bool) -> None:
        ok = set_autostart_enabled(bool(enabled))
        if ok and not self.prefs.get("followAntigravity", False):
            self.prefs["followAntigravity"] = True
            prefs_snap = dict(self.prefs)
            self._io_queue.put(lambda: write_json_atomic(PET_PREFS_PATH, prefs_snap))
            self._check_foreground_follow()
        if self.wardrobe.isVisible():
            self.wardrobe.refresh()

    def set_lock_position(self, locked: bool) -> None:
        self.prefs["lockPosition"] = bool(locked)
        write_json_atomic(PET_PREFS_PATH, self.prefs)

    def _check_foreground_follow(self) -> None:
        if self.hidden_by_user:
            return
        if not self.prefs.get("followAntigravity", False):
            if not self.isVisible():
                self.show()
            return
        should_show = is_antigravity_foreground(self.own_pid) or self.wardrobe.isVisible()
        if should_show and not self.isVisible():
            self.show()
            self.raise_()
        elif not should_show and self.isVisible():
            self.hide()

    def enterEvent(self, event: QtCore.QEvent) -> None:
        self.hovered = True
        self._ensure_fx_loop()
        super().enterEvent(event)

    def leaveEvent(self, event: QtCore.QEvent) -> None:
        self.hovered = False
        self._ensure_fx_loop()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        pos = event.position().toPoint()
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            if self.hat_badge_rect.contains(pos) or self._hit_quota_pill(pos):
                self.toggle_wardrobe()
                event.accept()
                return
            if self._hit_doll_pixel(pos):
                self.press_global = event.globalPosition().toPoint()
                self.press_local = pos
                self.drag_offset = self.press_global - self.frameGeometry().topLeft()
                self.dragging = False
                # Immediate plush press-in squish & directional lean (silent while pressing/dragging)
                cx = self.width() * 0.5
                norm_x = max(-1.0, min(1.0, (pos.x() - cx) / max(40.0, self._doll_size() * 0.36)))
                self.squish_target = 1.0
                self.squish_vel = max(self.squish_vel, 3.8)
                self.tilt_target = norm_x * 4.5
                self._ensure_fx_loop()
                event.accept()
                return
        elif event.button() == QtCore.Qt.MouseButton.RightButton:
            if self._hit_doll_pixel(pos) or self.hat_badge_rect.contains(pos) or self._hit_quota_pill(pos):
                self.toggle_wardrobe()
                event.accept()
                return
        event.ignore()

    def hideEvent(self, event: QtGui.QHideEvent) -> None:
        self.frame_timer.stop()
        self.fx_timer.stop()
        super().hideEvent(event)

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        if self.cur_pixmaps and not self.frame_timer.isActive():
            self.frame_timer.start(self.cur_durations[self.frame_idx % len(self.cur_durations)])

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self.press_global is not None and (event.buttons() & QtCore.Qt.MouseButton.LeftButton):
            if not self.prefs.get("lockPosition", False):
                cur = event.globalPosition().toPoint()
                if not self.dragging and (cur - self.press_global).manhattanLength() >= 6:
                    self.dragging = True
                    self.squish_target = 0.25
                    self._ensure_fx_loop()
                if self.dragging and self.drag_offset is not None:
                    self.move(cur - self.drag_offset)
                    if self.wardrobe.isVisible():
                        self._reposition_wardrobe()
            event.accept()
            return

        pos = event.position().toPoint()
        want_hand = self.hat_badge_rect.contains(pos) or self._hit_quota_pill(pos) or self._hit_doll_pixel(pos)
        if want_hand != self._cursor_hand:
            self._cursor_hand = want_hand
            self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor if want_hand else QtCore.Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self.press_global is not None:
            was_drag = self.dragging
            click_pos = self.press_local
            self.press_global = None
            self.press_local = None
            self.drag_offset = None
            self.dragging = False
            self.squish_target = 0.0
            self.tilt_target = 0.0
            self._ensure_fx_loop()
            if was_drag:
                self.prefs["x"], self.prefs["y"] = self.x(), self.y()
                prefs_snap = dict(self.prefs)
                self._io_queue.put(lambda: write_json_atomic(PET_PREFS_PATH, prefs_snap))
            else:
                self._handle_poke(click_pos=click_pos)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _get_backdrop_pixmap(self, logical_w: int, logical_h: int, dark: bool, oid: str, dpr: float) -> QtGui.QPixmap:
        key = (self.width(), self.height(), dark, oid, logical_w, round(dpr, 2))
        if self._backdrop_cache_key == key and self._backdrop_cache_pix is not None:
            return self._backdrop_cache_pix

        phys_w = int(round(self.width() * dpr))
        phys_h = int(round(self.height() * dpr))
        pix = QtGui.QPixmap(phys_w, phys_h)
        pix.setDevicePixelRatio(dpr)
        pix.fill(QtCore.Qt.GlobalColor.transparent)

        p = QtGui.QPainter(pix)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        ox = (self.width() - logical_w) // 2
        oy = self._top_pad() + 2

        if dark:
            aura_rgb = {
                "exotic-dancer": (118, 206, 198),
                "daily-academy": (184, 162, 242),
            }.get(oid, (168, 156, 236))
            aura_cx = ox + logical_w * 0.50
            aura_cy = oy + logical_h * 0.50
            aura_r = logical_w * 0.46
            grad = QtGui.QRadialGradient(aura_cx, aura_cy, aura_r)
            grad.setColorAt(0.0, QtGui.QColor(aura_rgb[0], aura_rgb[1], aura_rgb[2], 46))
            grad.setColorAt(0.55, QtGui.QColor(aura_rgb[0], aura_rgb[1], aura_rgb[2], 18))
            grad.setColorAt(1.0, QtGui.QColor(aura_rgb[0], aura_rgb[1], aura_rgb[2], 0))
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.drawEllipse(QtCore.QPointF(aura_cx, aura_cy), aura_r, aura_r)

        sh_cx = ox + logical_w * 0.50
        sh_cy = oy + logical_h * 0.905
        sh_rx = logical_w * 0.30
        sh_ry = logical_h * 0.058
        sh_grad = QtGui.QRadialGradient(sh_cx, sh_cy, sh_rx)
        sh_col = QtGui.QColor(10, 6, 22, 82) if dark else QtGui.QColor(54, 38, 82, 42)
        sh_grad.setColorAt(0.0, sh_col)
        sh_grad.setColorAt(0.65, QtGui.QColor(sh_col.red(), sh_col.green(), sh_col.blue(), sh_col.alpha() // 3))
        sh_grad.setColorAt(1.0, QtGui.QColor(sh_col.red(), sh_col.green(), sh_col.blue(), 0))
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(sh_grad)
        p.drawEllipse(QtCore.QPointF(sh_cx, sh_cy), sh_rx, sh_ry)
        p.end()

        self._backdrop_cache_key = key
        self._backdrop_cache_pix = pix
        return pix

    def _draw_four_point_star(self, painter: QtGui.QPainter, cx: float, cy: float, r: float, color: QtGui.QColor) -> None:
        inner = r * 0.27
        pts = [
            QtCore.QPointF(cx, cy - r),
            QtCore.QPointF(cx + inner, cy - inner),
            QtCore.QPointF(cx + r, cy),
            QtCore.QPointF(cx + inner, cy + inner),
            QtCore.QPointF(cx, cy + r),
            QtCore.QPointF(cx - inner, cy + inner),
            QtCore.QPointF(cx - r, cy),
            QtCore.QPointF(cx - inner, cy - inner),
        ]
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QtGui.QPolygonF(pts))

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)

        now = time.monotonic()
        dark = self.state.get("themeMode", "dark") != "light"
        sz = self._doll_size()

        # 1. Cached studio backlight aura (Dark mode) & soft grounding shadow under seated boots
        if self.cur_pixmaps:
            pix = self.cur_pixmaps[self.frame_idx % len(self.cur_pixmaps)]
            dpr = max(1.0, float(pix.devicePixelRatio()))
            logical_w = int(round(pix.width() / dpr))
            logical_h = int(round(pix.height() / dpr))
            ox = (self.width() - logical_w) // 2
            oy = self._top_pad() + 2

            backdrop = self._get_backdrop_pixmap(
                logical_w, logical_h, dark, self.state.get("outfitId", "classic-witch"), dpr
            )
            painter.drawPixmap(0, 0, backdrop)

            # 2. Doll sprite with 60fps squish-bounce spring + smootherstep zero-dip cross-dissolve
            dx, dy = 0.0, 0.0
            if self.active_reaction:
                elapsed = max(0.0, now - self.reaction_start_ts)
                prog = min(1.0, elapsed / max(0.2, self.reaction_duration_sec))
                env = math.sin(math.pi * prog)
                if self.active_reaction == "happy":
                    dy = -9.5 * env * abs(math.sin(elapsed * 6.8))
                elif self.active_reaction == "eyeroll":
                    dx = 3.8 * env * math.sin(elapsed * 24.0) * math.exp(-elapsed * 0.9)
                elif self.active_reaction == "pout":
                    dx = 2.4 * env * math.sin(elapsed * 12.0)
                elif self.active_reaction == "shy":
                    dx = 2.8 * env * math.sin(elapsed * 6.0)
                elif self.active_reaction == "smug":
                    dy = -2.2 * env * math.sin(elapsed * 5.0)

            # Volume-preserving jelly-plush squash/stretch + directional lean anchored at seated boots
            s_clamped = max(-0.95, min(1.25, self.squish_val))
            sx = 1.0 + 0.115 * s_clamped
            sy = 1.0 - 0.125 * s_clamped
            anchor_x = ox + logical_w * 0.50 + dx
            anchor_y = oy + logical_h * 0.91 + dy

            painter.save()
            painter.translate(anchor_x, anchor_y)
            if abs(self.tilt_deg) > 0.05:
                painter.rotate(self.tilt_deg)
            painter.scale(sx, sy)
            painter.translate(-logical_w * 0.50, -logical_h * 0.91)

            if self.blend_active and self.prev_pixmap is not None:
                raw_t = (now - self.blend_start_ts) / max(0.05, self.blend_duration_sec)
                e = smootherstep(raw_t)
                out_alpha = max(0.0, 1.0 - e * e)
                painter.setOpacity(out_alpha)
                painter.drawPixmap(0, 0, self.prev_pixmap)
                painter.setOpacity(e)
                painter.drawPixmap(0, 0, pix)
            else:
                painter.drawPixmap(0, 0, pix)
            painter.restore()

        # 3. Expanding pastel click ripple rings & star-burst particles
        for r in self.ripples:
            age = (now - r.born) / max(0.05, r.life)
            if 0.0 <= age < 1.0:
                ease_out = 1.0 - (1.0 - age) ** 3
                rad = 5.0 + ease_out * r.max_radius
                col = QtGui.QColor(r.color)
                col.setAlpha(int(210 * (1.0 - age) ** 1.4))
                painter.save()
                painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                painter.setPen(QtGui.QPen(col, max(1.0, 2.4 * (1.0 - age))))
                painter.drawEllipse(QtCore.QPointF(r.x, r.y), rad, rad)
                if r.double_ring and age > 0.14:
                    age2 = (age - 0.14) / 0.86
                    rad2 = 4.0 + (1.0 - (1.0 - age2) ** 3) * (r.max_radius * 0.72)
                    col2 = QtGui.QColor(r.color)
                    col2.setAlpha(int(155 * (1.0 - age2) ** 1.4))
                    painter.setPen(QtGui.QPen(col2, max(0.8, 1.6 * (1.0 - age2)), QtCore.Qt.PenStyle.DashLine))
                    painter.drawEllipse(QtCore.QPointF(r.x, r.y), rad2, rad2)
                painter.restore()

        for p in self.sparkles:
            age = (now - p.born) / max(0.05, p.life)
            if 0.0 <= age < 1.0:
                alpha = math.sin(math.pi * age)
                col = QtGui.QColor(p.color)
                col.setAlpha(int(245 * alpha))
                rad = p.size * (0.55 + 0.55 * math.sin(math.pi * min(1.0, age * 1.15)))
                if p.kind == "dot":
                    painter.setPen(QtCore.Qt.PenStyle.NoPen)
                    painter.setBrush(col)
                    painter.drawEllipse(QtCore.QPointF(p.x, p.y), rad * 0.45, rad * 0.45)
                else:
                    self._draw_four_point_star(painter, p.x, p.y, rad, col)

        # 4. Miniature collapsible witch-hat floating badge with smooth hover lift & glow
        ht = smootherstep(self.badge_hover_t)
        badge_alpha = 0.34 + 0.64 * ht
        badge_scale = 1.0 + 0.08 * ht
        bc = self.hat_badge_rect.center()
        painter.save()
        painter.setOpacity(badge_alpha)
        painter.translate(bc.x(), bc.y())
        painter.scale(badge_scale, badge_scale)
        painter.translate(-bc.x(), -bc.y())

        if ht > 0.05:
            glow = QtGui.QRadialGradient(bc, 22)
            glow.setColorAt(0.0, QtGui.QColor(236, 195, 130, int(90 * ht)))
            glow.setColorAt(1.0, QtGui.QColor(236, 195, 130, 0))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            painter.drawEllipse(bc, 22, 22)

        b_grad = QtGui.QLinearGradient(self.hat_badge_rect.topLeft(), self.hat_badge_rect.bottomLeft())
        if dark:
            b_grad.setColorAt(0.0, QtGui.QColor(42, 34, 68, 240))
            b_grad.setColorAt(1.0, QtGui.QColor(26, 20, 44, 240))
            pen_col = QtGui.QColor(200, 180, 236, 225)
        else:
            b_grad.setColorAt(0.0, QtGui.QColor(255, 253, 250, 244))
            b_grad.setColorAt(1.0, QtGui.QColor(244, 236, 228, 244))
            pen_col = QtGui.QColor(154, 136, 190, 225)
        painter.setBrush(b_grad)
        painter.setPen(QtGui.QPen(pen_col, 1.5, QtCore.Qt.PenStyle.DashLine))
        painter.drawEllipse(self.hat_badge_rect)
        icon_target = self.hat_badge_rect.adjusted(4, 4, -4, -4)
        painter.drawPixmap(icon_target, self.hat_badge_icon)
        painter.restore()

        # 5. Handcrafted double-stitched spoken dialogue bubble with soft drop shadow & pointer tail
        pill_text = ""
        pill_egg = False
        pill_opacity = 0.0
        if self.reaction_label:
            pill_text = self.reaction_label
            pill_egg = self.reaction_is_egg
            pill_opacity = smootherstep((now - self.reaction_start_ts) / 0.18)
        elif self.label_fade_out_text:
            pill_text = self.label_fade_out_text
            pill_egg = self.label_fade_out_egg
            pill_opacity = 1.0 - smootherstep((now - self.label_fade_out_start_ts) / 0.24)

        if pill_text and pill_opacity > 0.01:
            painter.save()
            painter.setOpacity(pill_opacity)
            font = QtGui.QFont("Microsoft YaHei UI", 8.5, QtGui.QFont.Weight.DemiBold)
            painter.setFont(font)
            fm = QtGui.QFontMetrics(font)
            max_text_w = self.width() - 32
            calc = fm.boundingRect(0, 0, max_text_w, 60, QtCore.Qt.AlignmentFlag.AlignCenter | QtCore.Qt.TextFlag.TextWordWrap, pill_text)
            bw = min(self.width() - 10, calc.width() + 26)
            bh = max(27, calc.height() + 11)
            bx = (self.width() - bw) / 2.0
            # Anchor bubble cleanly right above the doll's real top (hat tip vs ahoge)
            is_hat_on = self.state.get("outfitId") == "classic-witch" and bool(self.state.get("hatOn", True))
            head_top_y = (self._top_pad() + 2) + sz * (0.082 if is_hat_on else 0.168)
            base_by = max(4.0, head_top_y - bh - 12.0)
            by = base_by + (1.0 - pill_opacity) * 5.0
            rect = QtCore.QRectF(bx, by, bw, bh)

            # Soft elevation shadow
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(12, 8, 26, 72) if dark else QtGui.QColor(56, 42, 84, 34))
            painter.drawRoundedRect(rect.translated(0.0, 2.5), 13.5, 13.5)

            # Gradient velvet/cream body
            g = QtGui.QLinearGradient(rect.topLeft(), rect.bottomLeft())
            if pill_egg:
                if dark:
                    g.setColorAt(0.0, QtGui.QColor(68, 30, 54, 246))
                    g.setColorAt(1.0, QtGui.QColor(46, 20, 38, 246))
                    outer_col, stitch_col, ink = QtGui.QColor(245, 154, 180, 175), QtGui.QColor(255, 190, 210, 135), QtGui.QColor(255, 222, 232)
                else:
                    g.setColorAt(0.0, QtGui.QColor(255, 248, 250, 250))
                    g.setColorAt(1.0, QtGui.QColor(252, 236, 241, 250))
                    outer_col, stitch_col, ink = QtGui.QColor(186, 66, 102, 170), QtGui.QColor(214, 118, 148, 140), QtGui.QColor(138, 32, 66)
            else:
                if dark:
                    g.setColorAt(0.0, QtGui.QColor(42, 34, 68, 244))
                    g.setColorAt(1.0, QtGui.QColor(26, 20, 44, 244))
                    outer_col, stitch_col, ink = QtGui.QColor(198, 178, 234, 150), QtGui.QColor(174, 156, 218, 120), QtGui.QColor(242, 238, 250)
                else:
                    g.setColorAt(0.0, QtGui.QColor(255, 253, 250, 250))
                    g.setColorAt(1.0, QtGui.QColor(246, 238, 231, 250))
                    outer_col, stitch_col, ink = QtGui.QColor(176, 156, 206, 165), QtGui.QColor(156, 136, 192, 135), QtGui.QColor(38, 31, 51)

            painter.setBrush(g)
            painter.setPen(QtGui.QPen(outer_col, 1.1))
            painter.drawRoundedRect(rect, 13.5, 13.5)

            # Inner fine stitched thread hairline
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.setPen(QtGui.QPen(stitch_col, 1.0, QtCore.Qt.PenStyle.DashLine))
            painter.drawRoundedRect(rect.adjusted(2.5, 2.5, -2.5, -2.5), 11.0, 11.0)

            # Small cute downward speech tail pointing toward her head
            cx = rect.center().x()
            ty = rect.bottom() - 0.8
            tail_poly = QtGui.QPolygonF([
                QtCore.QPointF(cx - 5.5, ty),
                QtCore.QPointF(cx + 5.5, ty),
                QtCore.QPointF(cx, ty + 6.0),
            ])
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(g)
            painter.drawPolygon(tail_poly)
            painter.setPen(QtGui.QPen(outer_col, 1.1))
            painter.drawLine(QtCore.QPointF(cx - 5.5, ty + 0.3), QtCore.QPointF(cx, ty + 6.0))
            painter.drawLine(QtCore.QPointF(cx + 5.5, ty + 0.3), QtCore.QPointF(cx, ty + 6.0))

            painter.setPen(ink)
            painter.drawText(rect.adjusted(10, 2, -10, -2), QtCore.Qt.AlignmentFlag.AlignCenter | QtCore.Qt.TextFlag.TextWordWrap, pill_text)
            painter.restore()

        # 6. Click-revealed luxury Quota HUD pill with embedded micro progress strips
        parts = self._quota_compact_parts()
        q_alpha = self._quota_pill_opacity(now)
        if q_alpha > 0.01 and parts:
            painter.save()
            painter.setOpacity(q_alpha)
            slide_y = (1.0 - min(1.0, q_alpha / 0.96)) * 5.0
            qrect = QtCore.QRectF(self.quota_pill_rect).translated(0.0, slide_y)

            # Soft shadow
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(10, 6, 22, 76) if dark else QtGui.QColor(54, 38, 82, 34))
            painter.drawRoundedRect(qrect.translated(0.0, 2.0), 13.0, 13.0)

            qg = QtGui.QLinearGradient(qrect.topLeft(), qrect.bottomLeft())
            if dark:
                qg.setColorAt(0.0, QtGui.QColor(38, 30, 62, 238))
                qg.setColorAt(1.0, QtGui.QColor(22, 17, 38, 238))
                q_stroke, q_ink, bar_track = QtGui.QColor(194, 174, 232, 155), QtGui.QColor(240, 236, 248), QtGui.QColor(14, 10, 28, 190)
            else:
                qg.setColorAt(0.0, QtGui.QColor(255, 253, 250, 246))
                qg.setColorAt(1.0, QtGui.QColor(245, 238, 232, 246))
                q_stroke, q_ink, bar_track = QtGui.QColor(168, 148, 200, 170), QtGui.QColor(40, 31, 56), QtGui.QColor(222, 212, 234, 200)

            painter.setBrush(qg)
            painter.setPen(QtGui.QPen(q_stroke, 1.2, QtCore.Qt.PenStyle.DashLine))
            painter.drawRoundedRect(qrect, 13.0, 13.0)

            font = QtGui.QFont("Segoe UI", 8, QtGui.QFont.Weight.DemiBold)
            painter.setFont(font)
            fm = QtGui.QFontMetrics(font)

            seg_widths = [max(56, 12 + fm.horizontalAdvance(f"{lbl} {pct}%")) for lbl, pct in parts]
            gap = 14
            total_w = sum(seg_widths) + gap * max(0, len(parts) - 1)
            cx = qrect.center().x() - total_w / 2.0

            for idx, (lbl, pct) in enumerate(parts):
                sw = seg_widths[idx]
                tone = QtGui.QColor(quota_tone_hex(float(pct), dark))
                # Dot + label row
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(tone)
                painter.drawEllipse(QtCore.QPointF(cx + 3.5, qrect.top() + 9.5), 3.0, 3.0)
                painter.setPen(q_ink)
                painter.drawText(
                    QtCore.QRectF(cx + 9.0, qrect.top() + 1.0, sw - 6.0, 16.0),
                    QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft,
                    f"{lbl} {pct}%",
                )
                # Embedded micro progress strip directly underneath
                bar_rect = QtCore.QRectF(cx + 2.0, qrect.bottom() - 6.0, sw - 8.0, 2.8)
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(bar_track)
                painter.drawRoundedRect(bar_rect, 1.4, 1.4)
                fill_w = max(2.0, bar_rect.width() * (max(0, min(100, pct)) / 100.0))
                painter.setBrush(tone)
                painter.drawRoundedRect(QtCore.QRectF(bar_rect.left(), bar_rect.top(), fill_w, bar_rect.height()), 1.4, 1.4)

                cx += sw + gap
            painter.restore()


def main() -> int:
    log_path = Path(__file__).resolve().parent / "pet.log"
    try:
        mutex = acquire_single_instance_mutex()
        if mutex is False:
            return 0
        app = QtWidgets.QApplication(sys.argv)
        app.setQuitOnLastWindowClosed(False)
        pet = FumoPetWindow()
        if pet.prefs.get("followAntigravity", False) and not is_antigravity_foreground(pet.own_pid):
            pet.hide()
        else:
            pet.show()
            pet.raise_()
        return app.exec()
    except Exception:
        import traceback
        log_path.write_text(traceback.format_exc(), encoding="utf-8")
        raise


if __name__ == "__main__":
    sys.exit(main())
