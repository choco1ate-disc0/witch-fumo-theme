#!/usr/bin/env python3
"""Standalone Windows transparent topmost Fumo desktop pet window and entrypoint.

Modules:
  - pet_core.py: paths, connection tiers, quota/audio helpers, OS hooks, WebP decode
  - wardrobe_ui.py: tabbed stitched-felt wardrobe drawer & PlushSwitch control
  - fumo_pet.py: FumoPetWindow rendering, physics, Like burst system, and app entrypoint
"""

from __future__ import annotations

import math
import os
import queue
import random
import sys
import threading
import time
from pathlib import Path
from typing import Any

_PET_DIR = str(Path(__file__).resolve().parent)
if _PET_DIR not in sys.path:
    sys.path.insert(0, _PET_DIR)

from PIL import Image
from PySide6 import QtCore, QtGui, QtWidgets

from pet_core import (
    COMBO_THRESHOLD,
    COMBO_WINDOW_SEC,
    ENTRANCE_DIALOGUES,
    LIKE_BURST_SEC,
    LIKE_HOVER_GRACE_MS,
    LIKE_MAX_STEP,
    LIKE_RETURN_AMOUNT,
    LIKE_RETURN_BUBBLE_SEC,
    LIKE_SETTLE_DIALOGUES,
    LOGO_SVG_PATH,
    MAX_LIKE_FLOATERS,
    MAX_RIPPLES,
    MAX_SPARKLES,
    MIN_CLICK_GAP_SEC,
    OUTFITS_PATH,
    PET_PREFS_PATH,
    PLUGIN_ROOT,
    QUOTA_REVEAL_SEC,
    REACTION_DIALOGUES,
    REGULAR_REACTIONS,
    RETURN_LIKE_DIALOGUES,
    STATE_PATH,
    ClickRipple,
    LikeFloater,
    SparkleParticle,
    acquire_single_instance_mutex,
    compute_connection_status,
    format_star_short,
    is_antigravity_foreground,
    load_animated_webp,
    load_static_pixmap,
    play_sound_async,
    quota_tone_hex,
    read_json_safe,
    read_local_quota,
    render_svg_icon,
    set_autostart_enabled,
    smootherstep,
    sync_live_native_themes,
    write_json_atomic,
)
from wardrobe_ui import WardrobePopup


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
        self.prefs.setdefault("totalLikes", 0)
        self.prefs.setdefault("receivedLikes", 0)
        self.prefs.setdefault("returnLikeEnabled", True)
        self.prefs.setdefault("returnLikeIntervalMin", 30)
        self.prefs.setdefault("equippedAccessories", [])

        self.setWindowFlags(
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.Tool
            | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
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
        self._accessory_cache: dict[str, QtGui.QPixmap] = {}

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

        # Click burst sparkles, expanding magic ripples & Death Stranding +1 floaters
        self.sparkles: list[SparkleParticle] = []
        self.ripples: list[ClickRipple] = []
        self.like_floaters: list[LikeFloater] = []

        # Hover Like button (with 300ms leave grace) & 4.5s Like Burst window state
        self.like_badge_rect = QtCore.QRect()
        self.doll_bounds_rect = QtCore.QRect()
        self.like_btn_t = 0.0
        self.like_btn_target = 0.0
        self.like_btn_hovered = False
        self.like_burst_active = False
        self.like_burst_end_ts = 0.0
        self.like_burst_count = 0
        self.last_burst_like_ts = 0.0
        self.like_cooldown_until_ts = 0.0
        self.last_settle_line_by_tier: dict[str, str] = {}

        # Settlement & Passive Return-Like lavender-gold plush pill banner
        self.like_banner_kind = ""  # "settle" | "return"
        self.like_banner_title = ""
        self.like_banner_body = ""
        self.like_banner_start_ts = 0.0
        self.like_banner_until_ts = 0.0
        self.last_return_line = ""
        self.last_entrance_line = ""
        self._companion_elapsed_sec = 0.0
        self._pending_return_like = False

        # Orchestrated Star-5 Chibi entrance choreography & cute "duang" outfit pop-in state
        self.entrance_active = False
        self.entrance_start_ts = 0.0
        self.entrance_duration_sec = 1.55
        self.pop_in_active = False
        self.pop_in_start_ts = 0.0
        self.pop_in_duration_sec = 0.46
        self._pending_pop_in = False
        self._pending_entrance_sync = False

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

        self.entrance_timer = QtCore.QTimer(self)
        self.entrance_timer.setSingleShot(True)
        self.entrance_timer.timeout.connect(self._end_entrance)

        self._resize_commit_timer = QtCore.QTimer(self)
        self._resize_commit_timer.setSingleShot(True)
        self._resize_commit_timer.setInterval(180)
        self._resize_commit_timer.timeout.connect(self._commit_doll_size)

        self.like_hover_hide_timer = QtCore.QTimer(self)
        self.like_hover_hide_timer.setSingleShot(True)
        self.like_hover_hide_timer.setInterval(LIKE_HOVER_GRACE_MS)
        self.like_hover_hide_timer.timeout.connect(self._hide_like_btn_after_grace)

        self.companion_timer = QtCore.QTimer(self)
        self.companion_timer.setInterval(30_000)
        self.companion_timer.timeout.connect(self._on_companion_tick)
        self.companion_timer.start()

        self.follow_timer = QtCore.QTimer(self)
        self.follow_timer.setInterval(350)
        self.follow_timer.timeout.connect(self._check_foreground_follow)
        if self.prefs.get("followAntigravity", False):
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
        QtCore.QTimer.singleShot(140, self._maybe_play_initial_entrance)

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
        return 74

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
        w = max(sz + 64, 344)
        h = sz + top_pad + bot_pad
        self.setFixedSize(w, h)
        doll_left = (w - sz) // 2
        doll_right = doll_left + sz
        self.doll_bounds_rect = QtCore.QRect(doll_left, top_pad + 2, sz, sz)
        # Right upper safe zone: wardrobe witch-hat icon
        self.hat_badge_rect = QtCore.QRect(min(w - 44, doll_right - 16), top_pad + 22, 34, 34)
        # Left upper safe zone: Death Stranding lavender-gold mini Like button
        self.like_badge_rect = QtCore.QRect(max(12, doll_left - 20), top_pad + 22, 36, 36)
        pill_w = min(w - 24, 196)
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
                # Skip obsolete background warmups if user already changed doll size
                if prio > 0 and sz != self._doll_size():
                    continue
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
                                    if prio > 0 and sz != self._doll_size():
                                        imgs.clear()
                                        break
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
                                    if prio > 0:
                                        time.sleep(0.004)
                            if imgs:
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
            palette = [
                QtGui.QColor("#F6D68E"),
                QtGui.QColor("#CDB8FF"),
                QtGui.QColor("#8FE0D6"),
                QtGui.QColor("#F9AFC8"),
            ]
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

        if self.blend_active:
            if now - self.blend_start_ts >= self.blend_duration_sec:
                self.blend_active = False
                self.prev_pixmap = None
            else:
                still_need = True

        # Velvety soft-plush damped spring (single crisp tactile rebound, no rubbery jelly oscillation)
        k_spring = 320.0
        c_damp = 22.0
        acc = -k_spring * (self.squish_val - self.squish_target) - c_damp * self.squish_vel
        self.squish_vel += acc * dt
        self.squish_val += self.squish_vel * dt
        if abs(self.squish_val - self.squish_target) > 0.002 or abs(self.squish_vel) > 0.01:
            still_need = True
        else:
            self.squish_val = self.squish_target
            self.squish_vel = 0.0

        k_tilt = 260.0
        c_tilt = 20.5
        t_acc = -k_tilt * (self.tilt_deg - self.tilt_target) - c_tilt * self.tilt_vel
        self.tilt_vel += t_acc * dt
        self.tilt_deg += self.tilt_vel * dt
        if abs(self.tilt_deg - self.tilt_target) > 0.04 or abs(self.tilt_vel) > 0.1:
            still_need = True
        else:
            self.tilt_deg = self.tilt_target
            self.tilt_vel = 0.0

        # Smooth hover fade on mini witch-hat badge & mini lavender-gold Like button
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

        like_target = 1.0 if self.like_burst_active else self.like_btn_target
        if abs(self.like_btn_t - like_target) > 0.01:
            step = dt * 7.5
            if self.like_btn_t < like_target:
                self.like_btn_t = min(like_target, self.like_btn_t + step)
            else:
                self.like_btn_t = max(like_target, self.like_btn_t - step)
            still_need = True
        else:
            self.like_btn_t = like_target

        # 4.5s Like Burst countdown check
        if self.like_burst_active:
            if now >= self.like_burst_end_ts:
                self._finish_like_burst()
            else:
                still_need = True

        # Sparkle particles, expanding click ripples & +1 floating texts
        if self.sparkles:
            alive: list[SparkleParticle] = []
            for p in self.sparkles:
                if now - p.born < p.life:
                    p.x += p.vx * dt
                    p.y += p.vy * dt
                    p.vx *= 0.92
                    p.vy = p.vy * 0.92 - 18.0 * dt
                    alive.append(p)
            self.sparkles = alive[-MAX_SPARKLES:]
            if self.sparkles:
                still_need = True

        if self.ripples:
            self.ripples = [r for r in self.ripples if now - r.born < r.life][-MAX_RIPPLES:]
            if self.ripples:
                still_need = True

        if self.like_floaters:
            alive_f: list[LikeFloater] = []
            for fl in self.like_floaters:
                if now - fl.born < fl.life:
                    fl.x += fl.vx * dt
                    fl.y += fl.vy * dt
                    fl.vx *= 0.94
                    fl.vy *= 0.97
                    alive_f.append(fl)
            self.like_floaters = alive_f[-MAX_LIKE_FLOATERS:]
            if self.like_floaters:
                still_need = True

        if self.like_banner_kind:
            if now >= self.like_banner_until_ts + 0.34:
                self.like_banner_kind = ""
                self.like_banner_title = ""
                self.like_banner_body = ""
            else:
                still_need = True

        if self.like_cooldown_until_ts > 0.0:
            if now >= self.like_cooldown_until_ts:
                self.like_cooldown_until_ts = 0.0
            else:
                still_need = True

        if self.pop_in_active:
            if now - self.pop_in_start_ts >= self.pop_in_duration_sec:
                self.pop_in_active = False
            else:
                still_need = True

        if self.active_reaction or self.entrance_active:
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

    def _current_stars(self) -> int:
        stars, _title, _prog, _need = compute_connection_status(int(self.prefs.get("totalLikes", 0)))
        return stars

    def _current_outfit_dict(self) -> dict[str, Any]:
        stars = self._current_stars()
        outfits = [o for o in self.registry.get("outfits", []) if o.get("enabled", True)]
        chosen = next((o for o in outfits if o.get("id") == self.state.get("outfitId")), None)
        if chosen is not None and stars >= int(chosen.get("unlockStars", 0)):
            return chosen
        fallback = next((o for o in outfits if stars >= int(o.get("unlockStars", 0))), None)
        return fallback or (outfits[0] if outfits else {})

    def _current_variant_dict(self) -> dict[str, Any]:
        outfit = self._current_outfit_dict()
        variants = outfit.get("variants", {})
        if outfit.get("supportsHatToggle"):
            vkey = "hat_on" if self.state.get("hatOn", True) else "hat_off"
            if vkey in variants:
                return variants[vkey]
        return variants.get("hat_on") or next(iter(variants.values()), {})

    def _current_head_top_ratio(self) -> float:
        outfit = self._current_outfit_dict()
        ratios = outfit.get("headTopRatio") or {}
        vkey = self._current_accessory_variant_key()
        if vkey in ratios:
            return float(ratios[vkey])
        if "default" in ratios:
            return float(ratios["default"])
        return 0.082 if vkey == "hat_on" else 0.168

    def _promote_cached_animation(
        self, rel_path: str, sz: int
    ) -> tuple[list[QtGui.QPixmap], list[QtGui.QImage], list[int]] | None:
        key = (rel_path, sz)
        if key in self.anim_cache:
            # Refresh LRU position
            val = self.anim_cache.pop(key)
            self.anim_cache[key] = val
            return val
        with self.raw_cache_lock:
            predecoded = self.raw_image_cache.pop(key, None)
        if predecoded is not None:
            imgs, durs = predecoded
            pixs = []
            for im in imgs:
                px = QtGui.QPixmap.fromImage(im)
                px.setDevicePixelRatio(im.devicePixelRatio())
                pixs.append(px)
            while len(self.anim_cache) >= 12:
                self.anim_cache.pop(next(iter(self.anim_cache)))
            self.anim_cache[key] = (pixs, imgs, durs)
            return self.anim_cache[key]
        return None

    def _enqueue_decode(
        self,
        rel_path: str,
        prio: int,
        req_gen: int = 0,
        reset_frame: bool = True,
        crossfade_sec: float = 0.22,
    ) -> None:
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

    def _on_clip_decoded(
        self, rel_path: str, sz: int, req_gen: int, reset_frame: bool, crossfade_sec: float
    ) -> None:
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
        if self._pending_pop_in:
            self._pending_pop_in = False
            self._trigger_pop_in()
        if self._pending_entrance_sync:
            self._pending_entrance_sync = False
            self.entrance_start_ts = time.monotonic()
            self.reaction_start_ts = self.entrance_start_ts
            self.blend_active = False
            self.prev_pixmap = None
        # Evict stale-size cache entries once the crisp target-size clip is live
        stale_keys = [k for k in self.anim_cache if k[1] != sz]
        for k in stale_keys:
            self.anim_cache.pop(k, None)
        with self.raw_cache_lock:
            for k in [k for k in self.raw_image_cache if k[1] != sz]:
                self.raw_image_cache.pop(k, None)
        self.update()
        if self.isVisible():
            self.frame_timer.start(self.cur_durations[self.frame_idx])

    def _warm_current_reactions_async(self) -> None:
        # Warm only the active outfit's reactions, entrance, and sibling hat variant to keep startup CPU/RAM lean
        variant = self._current_variant_dict()
        overlay = variant.get("overlay", {})
        ent = overlay.get("entrance")
        if isinstance(ent, dict) and ent.get("src"):
            self._enqueue_decode(ent["src"], prio=1)
        reactions = overlay.get("reactions", {})
        for r in reactions.values():
            rel = r.get("src", "")
            if rel:
                self._enqueue_decode(rel, prio=1)
        preset = "stopmotion" if self.state.get("animationPreset") == "stopmotion" else "smooth"
        cur_outfit = self._current_outfit_dict()
        if cur_outfit.get("supportsHatToggle"):
            for v in (cur_outfit.get("variants") or {}).values():
                idle_rel = (v.get("overlay") or {}).get(preset, "")
                if idle_rel:
                    self._enqueue_decode(idle_rel, prio=2)

    def _play_clip(
        self,
        rel_path: str,
        reset_frame: bool = True,
        crossfade_sec: float = 0.22,
        sync_first: bool = False,
    ) -> None:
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
            self._enqueue_decode(
                rel_path, prio=0, req_gen=req_gen, reset_frame=reset_frame, crossfade_sec=crossfade_sec
            )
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
        if self._pending_pop_in:
            self._pending_pop_in = False
            self._trigger_pop_in()
        self.update()
        if self.isVisible():
            self.frame_timer.start(self.cur_durations[self.frame_idx])

    def _load_idle_animation(
        self, keep_phase: bool = False, crossfade_sec: float = 0.30, sync_first: bool = False
    ) -> None:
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
        """Apply refined soft-plush cushion rebound & subtle directional lean."""
        self.squish_target = 0.0
        self.tilt_target = 0.0
        boost = 1.0 + 0.14 * min(3, max(0, intensity - 1))

        if click_pos is not None:
            cx = self.width() * 0.5
            norm_x = max(-1.0, min(1.0, (click_pos.x() - cx) / max(40.0, self._doll_size() * 0.36)))
            head_y = self._top_pad() + self._doll_size() * 0.42
            is_head_pat = click_pos.y() < head_y
            tilt_kick = -norm_x * 36.0 * boost
            if abs(tilt_kick) < 10.0:
                tilt_kick = random.choice((-14.0, 14.0)) * boost
            self.tilt_vel += tilt_kick
            self.squish_vel = -(4.4 if is_head_pat else 3.8) * boost
        else:
            self.squish_vel = -4.0 * boost
            self.tilt_vel += random.choice((-16.0, 16.0)) * boost
        self._ensure_fx_loop()

    def _trigger_reaction(
        self,
        key: str,
        is_egg: bool = False,
        click_pos: QtCore.QPoint | None = None,
        speak: bool = True,
        play_sfx: bool = True,
        duration_ms_override: int | None = None,
    ) -> None:
        variant = self._current_variant_dict()
        r_cfg = variant.get("overlay", {}).get("reactions", {}).get(key)
        if not r_cfg:
            return
        self.label_fade_out_text = ""
        self.active_reaction = key
        self.reaction_is_egg = is_egg
        self.reaction_label = self._pick_dialogue(key, r_cfg.get("label", key)) if speak else ""
        self.reaction_start_ts = time.monotonic()

        if duration_ms_override is not None:
            dur_ms = max(900, int(duration_ms_override))
        else:
            dur_ms = (
                max(2100, int(r_cfg.get("durationMs", 1800)))
                if is_egg
                else max(1850, int(r_cfg.get("durationMs", 1450)))
            )
        self.reaction_duration_sec = dur_ms / 1000.0

        if play_sfx:
            play_sound_async(f"poke-{key}.wav", self._sound_on())
        origin = click_pos or QtCore.QPoint(self.width() // 2, self._top_pad() + self._doll_size() // 2)
        self._spawn_click_sparkles(origin, is_egg=is_egg, intensity=3 if is_egg else 1)

        rel = r_cfg.get("src", "")
        if rel:
            self._play_clip(rel, reset_frame=True, crossfade_sec=0.16 if is_egg else 0.22)

        self._ensure_fx_loop()
        self.reaction_timer.start(dur_ms)

    def _is_like_on_cooldown(self, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        return t < self.like_cooldown_until_ts

    def _pick_settle_dialogue(self, tier_key: str, sent: int) -> str:
        pool = LIKE_SETTLE_DIALOGUES.get(tier_key) or ["收到啦。"]
        last = self.last_settle_line_by_tier.get(tier_key)
        choices = [line for line in pool if line != last] or pool
        chosen = random.choice(choices)
        self.last_settle_line_by_tier[tier_key] = chosen
        return chosen.format(n=sent)

    def _hide_like_btn_after_grace(self) -> None:
        if not self.like_burst_active and not self.like_btn_hovered:
            self.like_btn_target = 0.0
            self._ensure_fx_loop()

    def _hit_like_burst_zone(self, pos: QtCore.QPoint) -> bool:
        """During the 4.5s Like Burst window, expand hit zone to the entire doll bounds + Like button."""
        if self.like_badge_rect.adjusted(-8, -8, 8, 8).contains(pos):
            return True
        if self.doll_bounds_rect.adjusted(10, 8, -10, -4).contains(pos):
            return True
        return self._hit_doll_pixel(pos)

    def _start_like_burst(self, click_pos: QtCore.QPoint) -> None:
        now = time.monotonic()
        if self._is_like_on_cooldown(now):
            return
        self.like_hover_hide_timer.stop()
        self.like_btn_target = 1.0
        self.like_burst_active = True
        self.like_burst_end_ts = now + LIKE_BURST_SEC
        self.like_burst_count = 0
        self.recent_clicks.clear()
        self.like_banner_kind = ""
        self._register_burst_like(click_pos)

    def _register_burst_like(self, click_pos: QtCore.QPoint) -> None:
        now = time.monotonic()
        if now - self.last_burst_like_ts < 0.024:
            return
        self.last_burst_like_ts = now
        self.like_burst_count += 1
        count = self.like_burst_count

        step = min(LIKE_MAX_STEP, count - 1)
        play_sound_async(f"like-step-{step:02d}.wav", self._sound_on(), min_gap_sec=0.030)

        fx = max(36.0, min(self.width() - 36.0, float(click_pos.x()) + random.uniform(-16.0, 16.0)))
        fy = max(62.0, min(self.height() - 48.0, float(click_pos.y()) - random.uniform(8.0, 20.0)))
        use_gold = (count % 2 == 1)
        txt_col = QtGui.QColor("#F7DC98") if use_gold else QtGui.QColor("#DFC8FF")
        star_col = QtGui.QColor("#ECC978") if not use_gold else QtGui.QColor("#C6A8FA")
        self.like_floaters.append(
            LikeFloater(
                x=fx,
                y=fy,
                vx=random.uniform(-24.0, 24.0),
                vy=-random.uniform(54.0, 76.0),
                born=now,
                life=0.82,
                text="+1",
                color=txt_col,
                star_color=star_col,
                scale=min(1.24, 0.96 + min(count, 24) * 0.011),
            )
        )
        if len(self.like_floaters) > MAX_LIKE_FLOATERS:
            self.like_floaters = self.like_floaters[-MAX_LIKE_FLOATERS:]

        for _ in range(2):
            ang = random.uniform(-math.pi * 0.85, -math.pi * 0.15)
            spd = random.uniform(34.0, 74.0)
            self.sparkles.append(
                SparkleParticle(
                    x=fx + random.uniform(-8.0, 8.0),
                    y=fy + random.uniform(-4.0, 6.0),
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd,
                    size=random.uniform(5.2, 8.8),
                    born=now,
                    life=random.uniform(0.42, 0.62),
                    color=random.choice((QtGui.QColor("#F5D88E"), QtGui.QColor("#D5BCFF"), QtGui.QColor("#FFF4D8"))),
                    kind="star",
                )
            )
        if len(self.sparkles) > MAX_SPARKLES:
            self.sparkles = self.sparkles[-MAX_SPARKLES:]

        if count % 2 == 1:
            self.ripples.append(
                ClickRipple(
                    x=float(click_pos.x()),
                    y=float(click_pos.y()),
                    born=now,
                    life=0.34,
                    max_radius=26.0 + min(18.0, count * 0.6),
                    color=QtGui.QColor("#ECCB82") if count % 4 == 1 else QtGui.QColor("#CDB6FC"),
                    double_ring=(count >= 15 and count % 5 == 0),
                )
            )
            if len(self.ripples) > MAX_RIPPLES:
                self.ripples = self.ripples[-MAX_RIPPLES:]

        self.squish_target = 0.0
        self.tilt_target = 0.0
        self.squish_vel = -min(4.2, 2.5 + min(count, 20) * 0.08)
        self.tilt_vel += random.choice((-10.0, 10.0))
        self._ensure_fx_loop()

    def _finish_like_burst(self) -> None:
        now = time.monotonic()
        sent = max(0, self.like_burst_count)
        self.like_burst_active = False
        self.like_burst_count = 0
        self.recent_clicks.clear()
        if not self.hovered and not self.like_btn_hovered:
            self.like_hover_hide_timer.start()

        if sent <= 0:
            self.update()
            return

        old_total = int(self.prefs.get("totalLikes", 0))
        old_stars, old_title, _, _ = compute_connection_status(old_total)
        new_total = old_total + sent
        new_stars, new_title, _, _ = compute_connection_status(new_total)
        self.prefs["totalLikes"] = new_total
        prefs_snap = dict(self.prefs)
        self._io_queue.put(lambda: write_json_atomic(PET_PREFS_PATH, prefs_snap))
        if self.wardrobe.isVisible():
            self.wardrobe.refresh_connection_section()
            if new_stars > old_stars:
                self.wardrobe.refresh()

        center_pt = QtCore.QPoint(self.width() // 2, self._top_pad() + self._doll_size() // 2)
        star_suffix = ""
        if new_stars > old_stars:
            unlocked_names = [
                a.get("name", "")
                for a in self.registry.get("accessories", [])
                if old_stars < int(a.get("unlockStars", 0)) <= new_stars
            ] + [
                o.get("name", "")
                for o in self.registry.get("outfits", [])
                if o.get("enabled", True) and old_stars < int(o.get("unlockStars", 0)) <= new_stars
            ]
            star_tag = format_star_short(new_stars)
            got_decade_title = (new_stars >= 10) and ((new_stars // 10) > (old_stars // 10)) and (new_title != old_title)
            if unlocked_names and got_decade_title:
                star_suffix = f" · 升至 {star_tag} 获「{new_title}」+「{'、'.join(unlocked_names)}」！"
            elif unlocked_names:
                star_suffix = f" · 升至 {star_tag} 解锁「{'、'.join(unlocked_names)}」！"
            elif got_decade_title:
                star_suffix = f" · 升至 {star_tag} 获称号「{new_title}」！"
            else:
                star_suffix = f" · 升至 {star_tag}！"

        if sent == 1:
            tier_key = "egg_one"
            react_key = "eyeroll"
            is_egg_react = True
            settle_sec = 2.45
            title = f"✦ 已送出 1 个赞{star_suffix}"
            play_sound_async("poke-pout.wav", self._sound_on(), min_gap_sec=0.05)
        elif sent <= 5:
            tier_key = "low"
            react_key = "pout"
            is_egg_react = False
            settle_sec = 2.15
            title = f"✦ 已送出 {sent} 个赞{star_suffix}"
            play_sound_async("like-finish.wav", self._sound_on(), min_gap_sec=0.05)
        elif sent <= 19:
            tier_key = "mid"
            react_key = "happy"
            is_egg_react = False
            settle_sec = 2.20
            title = f"✦ 已送出 {sent} 个赞{star_suffix}"
            play_sound_async("like-finish.wav", self._sound_on(), min_gap_sec=0.05)
        elif sent <= 39:
            tier_key = "high"
            react_key = "smug"
            is_egg_react = False
            settle_sec = 2.25
            title = f"✦ 已送出 {sent} 个赞{star_suffix}"
            play_sound_async("like-finish.wav", self._sound_on(), min_gap_sec=0.05)
            self.squish_vel = -4.8
            self._spawn_click_sparkles(center_pt, is_egg=False, intensity=3)
        else:
            tier_key = "egg_overdrive"
            react_key = "shy"
            is_egg_react = False
            settle_sec = 2.65
            title = f"✦ 已送出 {sent} 个赞{star_suffix}"
            play_sound_async("like-finish.wav", self._sound_on(), min_gap_sec=0.05)
            self.squish_vel = -5.6
            self.tilt_vel += random.choice((-24.0, 24.0))
            self._spawn_click_sparkles(center_pt, is_egg=False, intensity=4)

        self.like_banner_kind = "settle"
        self.like_banner_title = title
        self.like_banner_body = self._pick_settle_dialogue(tier_key, sent)
        self.like_banner_start_ts = now
        self.like_banner_until_ts = now + settle_sec
        self.like_cooldown_until_ts = now + settle_sec

        self._trigger_reaction(
            react_key,
            is_egg=is_egg_react,
            click_pos=center_pt,
            speak=False,
            play_sfx=False,
            duration_ms_override=int(round(settle_sec * 1000)),
        )
        self._ensure_fx_loop()

    def _on_companion_tick(self) -> None:
        if not self.prefs.get("returnLikeEnabled", True):
            return
        self._companion_elapsed_sec += 30.0
        interval_sec = max(60.0, float(self.prefs.get("returnLikeIntervalMin", 30)) * 60.0)
        if self._companion_elapsed_sec >= interval_sec:
            self._companion_elapsed_sec = 0.0
            if self.isVisible() and not self.like_burst_active and not self.active_reaction:
                self._trigger_return_like()
            else:
                self._pending_return_like = True

    def _trigger_return_like(self) -> None:
        if self.like_burst_active or not self.isVisible():
            return
        self._pending_return_like = False
        now = time.monotonic()

        self.prefs["receivedLikes"] = int(self.prefs.get("receivedLikes", 0)) + LIKE_RETURN_AMOUNT
        prefs_snap = dict(self.prefs)
        self._io_queue.put(lambda: write_json_atomic(PET_PREFS_PATH, prefs_snap))
        if self.wardrobe.isVisible():
            self.wardrobe.refresh_connection_section()

        choices = [line for line in RETURN_LIKE_DIALOGUES if line != self.last_return_line] or RETURN_LIKE_DIALOGUES
        spoken = random.choice(choices)
        self.last_return_line = spoken

        self.like_banner_kind = "return"
        self.like_banner_title = f"✦ 回赠你 +{LIKE_RETURN_AMOUNT} 个赞"
        self.like_banner_body = spoken
        self.like_banner_start_ts = now
        self.like_banner_until_ts = now + LIKE_RETURN_BUBBLE_SEC

        play_sound_async("like-return.wav", self._sound_on(), min_gap_sec=0.1)
        head_pt = QtCore.QPoint(self.width() // 2, self._top_pad() + int(self._doll_size() * 0.30))
        for _ in range(5):
            ang = random.uniform(-math.pi * 0.9, -math.pi * 0.1)
            spd = random.uniform(22.0, 48.0)
            self.sparkles.append(
                SparkleParticle(
                    x=float(head_pt.x()) + random.uniform(-22.0, 22.0),
                    y=float(head_pt.y()) + random.uniform(-8.0, 8.0),
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - 10.0,
                    size=random.uniform(5.5, 8.5),
                    born=now,
                    life=random.uniform(0.65, 0.95),
                    color=random.choice((QtGui.QColor("#F4D68C"), QtGui.QColor("#D2BCFA"))),
                    kind="star",
                )
            )
        if len(self.sparkles) > MAX_SPARKLES:
            self.sparkles = self.sparkles[-MAX_SPARKLES:]
        self._ensure_fx_loop()

    def set_return_like_enabled(self, enabled: bool) -> None:
        self.prefs["returnLikeEnabled"] = bool(enabled)
        prefs_snap = dict(self.prefs)
        self._io_queue.put(lambda: write_json_atomic(PET_PREFS_PATH, prefs_snap))
        if enabled:
            play_sound_async("ui-switch.wav", self._sound_on())
        if self.wardrobe.isVisible():
            self.wardrobe.refresh()

    def toggle_accessory(self, acc_id: str) -> None:
        stars, _title, _prog, _need = compute_connection_status(int(self.prefs.get("totalLikes", 0)))
        acc = next((a for a in self.registry.get("accessories", []) if a.get("id") == acc_id), None)
        if not acc or stars < int(acc.get("unlockStars", 0)):
            return
        equipped = list(self.prefs.get("equippedAccessories") or [])
        if acc_id in equipped:
            equipped = [x for x in equipped if x != acc_id]
        else:
            equipped.append(acc_id)
        self.prefs["equippedAccessories"] = equipped
        prefs_snap = dict(self.prefs)
        self._io_queue.put(lambda: write_json_atomic(PET_PREFS_PATH, prefs_snap))
        play_sound_async("ui-switch.wav", self._sound_on())
        if self.wardrobe.isVisible():
            self.wardrobe.refresh_accessories_section()
        self.update()

    def clear_accessories(self) -> None:
        if not self.prefs.get("equippedAccessories"):
            return
        self.prefs["equippedAccessories"] = []
        prefs_snap = dict(self.prefs)
        self._io_queue.put(lambda: write_json_atomic(PET_PREFS_PATH, prefs_snap))
        play_sound_async("ui-switch.wav", self._sound_on())
        if self.wardrobe.isVisible():
            self.wardrobe.refresh_accessories_section()
        self.update()

    def _get_accessory_pixmap(self, rel_path: str) -> QtGui.QPixmap | None:
        cached = self._accessory_cache.get(rel_path)
        if cached is not None:
            return cached
        abs_p = PLUGIN_ROOT / rel_path
        if not abs_p.exists():
            return None
        pix = QtGui.QPixmap(str(abs_p))
        if pix.isNull():
            return None
        self._accessory_cache[rel_path] = pix
        return pix

    def _current_accessory_variant_key(self) -> str:
        outfit = self._current_outfit_dict()
        if outfit.get("supportsHatToggle") and self.state.get("hatOn", True):
            return "hat_on"
        return "default"

    def _draw_accessories_overlay(
        self,
        painter: QtGui.QPainter,
        logical_w: int,
        logical_h: int,
        dpr: float,
        now: float,
        layer: str = "front",
    ) -> None:
        equipped = set(self.prefs.get("equippedAccessories") or [])
        if not equipped:
            return
        stars, _title, _prog, _need = compute_connection_status(int(self.prefs.get("totalLikes", 0)))
        oid = str(self.state.get("outfitId", "classic-witch"))
        vkey = self._current_accessory_variant_key()
        for acc in self.registry.get("accessories", []):
            if str(acc.get("layer", "front")) != layer:
                continue
            aid = acc.get("id", "")
            if aid not in equipped or stars < int(acc.get("unlockStars", 0)):
                continue
            src = acc.get("src", "")
            if not src:
                continue
            anchors = acc.get("anchors") or {}
            cfg = (
                anchors.get(f"{oid}/{vkey}")
                or anchors.get(oid)
                or anchors.get(vkey)
                or anchors.get("default")
            )
            if not cfg:
                continue
            scale = float(cfg.get("scale", 0.18))
            target_px = max(16.0, logical_w * scale)
            pix = self._get_accessory_pixmap(src)
            if pix is None:
                continue
            ax = float(cfg.get("x", 0.5)) * logical_w
            ay = float(cfg.get("y", 0.25)) * logical_h
            float_amp = float(acc.get("floatAmp", 0.0))
            if float_amp > 0.0:
                float_spd = float(acc.get("floatSpeed", 2.0))
                ay += math.sin(now * float_spd) * (logical_h * float_amp)
            rot = float(cfg.get("rotate", 0.0))

            painter.save()
            painter.translate(ax, ay)
            if abs(rot) > 0.05:
                painter.rotate(rot)
            half = target_px * 0.5
            painter.drawPixmap(
                QtCore.QRectF(-half, -half, target_px, target_px),
                pix,
                QtCore.QRectF(pix.rect()),
            )
            painter.restore()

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

    def _has_entrance_effect(self) -> bool:
        outfit = self._current_outfit_dict()
        if outfit.get("hasEntrance"):
            return True
        ent = self._current_variant_dict().get("overlay", {}).get("entrance")
        return bool(isinstance(ent, dict) and ent.get("src") and (PLUGIN_ROOT / ent["src"]).exists())

    def _trigger_pop_in(self) -> None:
        """Play a crisp, cute Q-bouncy 'duang' scale pop-in from bottom-center when an outfit appears."""
        now = time.monotonic()
        self.pop_in_active = True
        self.pop_in_start_ts = now
        self.blend_active = False
        self.prev_pixmap = None
        # Light 6-star micro twinkle around the doll so outfit swaps feel crisp & lively
        cx = self.width() * 0.5
        cy = self._top_pad() + self._doll_size() * 0.58
        palette = (QtGui.QColor("#F7DC98"), QtGui.QColor("#D6BCFF"), QtGui.QColor("#FFF6DC"))
        for i in range(6):
            ang = (2.0 * math.pi * i / 6.0) + random.uniform(-0.25, 0.25)
            spd = random.uniform(36.0, 74.0)
            self.sparkles.append(
                SparkleParticle(
                    x=cx + random.uniform(-14.0, 14.0),
                    y=cy + random.uniform(-14.0, 10.0),
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - 20.0,
                    size=random.uniform(5.5, 9.2),
                    born=now,
                    life=random.uniform(0.38, 0.56),
                    color=random.choice(palette),
                    kind="star",
                )
            )
        if len(self.sparkles) > MAX_SPARKLES:
            self.sparkles = self.sparkles[-MAX_SPARKLES:]
        self._ensure_fx_loop()

    def _maybe_play_initial_entrance(self) -> None:
        if not self.isVisible():
            return
        if self._has_entrance_effect():
            self._trigger_entrance_animation(speak=True)
        else:
            self._trigger_pop_in()

    def _trigger_entrance_animation(self, speak: bool = True) -> None:
        now = time.monotonic()
        self.reaction_timer.stop()
        self.active_reaction = None
        self.label_fade_out_text = ""

        ent_cfg = self._current_variant_dict().get("overlay", {}).get("entrance")
        has_clip = isinstance(ent_cfg, dict) and bool(ent_cfg.get("src")) and (PLUGIN_ROOT / ent_cfg["src"]).exists()
        dur_ms = int(ent_cfg.get("durationMs", 1550)) if isinstance(ent_cfg, dict) else 1550
        dur_ms = max(1100, dur_ms)

        self.entrance_active = True
        self.entrance_start_ts = now
        self.entrance_duration_sec = dur_ms / 1000.0
        self.reaction_is_egg = False
        self.reaction_start_ts = now
        if speak:
            choices = [line for line in ENTRANCE_DIALOGUES if line != self.last_entrance_line] or ENTRANCE_DIALOGUES
            chosen = random.choice(choices)
            self.last_entrance_line = chosen
            self.reaction_label = chosen
        else:
            self.reaction_label = ""

        # Sparkling rising starlight arpeggio + joyful spring pop + star shower
        sfx = "entrance-magic.wav" if (PLUGIN_ROOT / "assets" / "sounds" / "entrance-magic.wav").exists() else "like-finish.wav"
        play_sound_async(sfx, self._sound_on(), min_gap_sec=0.1)
        self.squish_target = 0.0
        self.squish_vel = -2.6
        self.tilt_target = 0.0
        self.tilt_vel = random.choice((-10.0, 10.0))

        center_pt = QtCore.QPoint(self.width() // 2, self._top_pad() + int(self._doll_size() * 0.56))
        self.ripples.append(
            ClickRipple(
                x=float(center_pt.x()),
                y=float(center_pt.y()),
                born=now,
                life=0.68,
                max_radius=self._doll_size() * 0.42,
                color=QtGui.QColor("#F2D28B"),
                double_ring=True,
            )
        )
        palette = [
            QtGui.QColor("#F8DC94"),
            QtGui.QColor("#D6BCFF"),
            QtGui.QColor("#FFF6DC"),
            QtGui.QColor("#F6B6D2"),
        ]
        for i in range(18):
            ang = (2.0 * math.pi * i / 18.0) + random.uniform(-0.18, 0.18)
            spd = random.uniform(52.0, 128.0)
            self.sparkles.append(
                SparkleParticle(
                    x=float(center_pt.x()) + random.uniform(-16.0, 16.0),
                    y=float(center_pt.y()) + random.uniform(-18.0, 14.0),
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - random.uniform(22.0, 52.0),
                    size=random.uniform(6.5, 12.2),
                    born=now,
                    life=random.uniform(0.62, 1.05),
                    color=random.choice(palette),
                    kind="dot" if (i % 4 == 3) else "star",
                )
            )
        if len(self.sparkles) > MAX_SPARKLES:
            self.sparkles = self.sparkles[-MAX_SPARKLES:]

        if has_clip and isinstance(ent_cfg, dict):
            self._pending_entrance_sync = (ent_cfg["src"], self._doll_size()) not in self.anim_cache
            self._play_clip(ent_cfg["src"], reset_frame=True, crossfade_sec=0.0)
        else:
            self._pending_entrance_sync = False
            self._load_idle_animation(keep_phase=False, crossfade_sec=0.0)

        self._ensure_fx_loop()
        self.entrance_timer.start(dur_ms)

    def _end_entrance(self) -> None:
        if not self.entrance_active:
            return
        self.entrance_active = False
        if self.reaction_label:
            self.label_fade_out_text = self.reaction_label
            self.label_fade_out_egg = False
            self.label_fade_out_start_ts = time.monotonic()
            self.reaction_label = ""
        self._load_idle_animation(keep_phase=False, crossfade_sec=0.32)
        self._ensure_fx_loop()

    def _handle_poke(self, click_pos: QtCore.QPoint | None = None) -> None:
        now = time.monotonic()
        if self._is_like_on_cooldown(now) or now - self.last_click_ts < MIN_CLICK_GAP_SEC:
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
        sz = self._doll_size()
        ox = (self.width() - sz) // 2
        oy = self._top_pad() + 2
        if sz <= 0:
            return False
        ix = int(round((pos.x() - ox) * (img.width() / float(sz))))
        iy = int(round((pos.y() - oy) * (img.height() / float(sz))))
        if 0 <= ix < img.width() and 0 <= iy < img.height():
            return QtGui.qAlpha(img.pixel(ix, iy)) >= 16
        return False

    def _hit_quota_pill(self, pos: QtCore.QPoint) -> bool:
        return self._quota_pill_opacity(time.monotonic()) > 0.15 and self.quota_pill_rect.contains(pos)

    def _reposition_wardrobe(self) -> None:
        """Silently reposition the open wardrobe beside the doll."""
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
            if self._has_entrance_effect():
                self._trigger_entrance_animation(speak=True)
            else:
                self._trigger_pop_in()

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
        prev_oid = self.state.get("outfitId")
        if "outfitId" in patch:
            target = next((o for o in self.registry.get("outfits", []) if o.get("id") == patch["outfitId"]), None)
            if target is not None and self._current_stars() < int(target.get("unlockStars", 0)):
                return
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
        if self.entrance_active:
            self.entrance_timer.stop()
            self.entrance_active = False

        switched_outfit = "outfitId" in patch and patch["outfitId"] != prev_oid
        if switched_outfit and self._has_entrance_effect():
            self._pending_pop_in = False
            self._trigger_entrance_animation(speak=True)
        elif switched_outfit:
            # Wait for the exact frame the new outfit sprite is ready, then pop in with a crisp 'duang'!
            self._pending_pop_in = True
            self._load_idle_animation(keep_phase=False, crossfade_sec=0.0)
        else:
            self._load_idle_animation(keep_phase=True, crossfade_sec=0.26)
        if self.wardrobe.isVisible():
            self.wardrobe.refresh()
        self.update()
        QtCore.QTimer.singleShot(150, self._warm_current_reactions_async)

    def preview_doll_size(self, sz: int) -> None:
        """60fps instant GPU-scaled live size preview while dragging the slider (zero decode stall)."""
        target = max(160, min(380, int(sz)))
        if target == self._doll_size():
            return
        old_center_x = self.x() + self.width() // 2
        old_bottom_y = self.y() + self.height()
        self.prefs["sizePx"] = target
        self._backdrop_cache_key = None
        self._apply_window_geometry(initial=False)
        nx = old_center_x - self.width() // 2
        ny = old_bottom_y - self.height()
        self.move(nx, ny)
        self.prefs["x"], self.prefs["y"] = nx, ny
        self.update()
        self._resize_commit_timer.start()

    def _commit_doll_size(self) -> None:
        """Persist final size and silently decode native HiDPI frames in background without blanking."""
        self._resize_commit_timer.stop()
        prefs_snap = dict(self.prefs)
        self._io_queue.put(lambda: write_json_atomic(PET_PREFS_PATH, prefs_snap))
        self._load_idle_animation(keep_phase=True, crossfade_sec=0.0)
        QtCore.QTimer.singleShot(180, self._warm_current_reactions_async)

    def set_doll_size(self, sz: int) -> None:
        self.preview_doll_size(sz)
        self._commit_doll_size()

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
        if enabled:
            if not self.follow_timer.isActive():
                self.follow_timer.start()
        else:
            self.follow_timer.stop()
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
        self.like_btn_hovered = False
        if not self.like_burst_active:
            self.like_hover_hide_timer.start()
        self._ensure_fx_loop()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        pos = event.position().toPoint()
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            if self.hat_badge_rect.contains(pos) or self._hit_quota_pill(pos):
                self.toggle_wardrobe()
                event.accept()
                return
            if self.like_burst_active and self._hit_like_burst_zone(pos):
                self._register_burst_like(pos)
                event.accept()
                return
            if self.like_btn_t > 0.15 and self.like_badge_rect.adjusted(-4, -4, 4, 4).contains(pos):
                if not self._is_like_on_cooldown():
                    self._start_like_burst(pos)
                event.accept()
                return
            if self._hit_doll_pixel(pos):
                self.press_global = event.globalPosition().toPoint()
                self.press_local = pos
                self.drag_offset = self.press_global - self.frameGeometry().topLeft()
                self.dragging = False
                cx = self.width() * 0.5
                norm_x = max(-1.0, min(1.0, (pos.x() - cx) / max(40.0, self._doll_size() * 0.36)))
                self.squish_target = 0.55
                self.squish_vel = max(self.squish_vel, 2.2)
                self.tilt_target = norm_x * 2.4
                self._ensure_fx_loop()
                event.accept()
                return
        elif event.button() == QtCore.Qt.MouseButton.RightButton:
            if (
                self._hit_doll_pixel(pos)
                or self.hat_badge_rect.contains(pos)
                or self._hit_quota_pill(pos)
                or (self.like_btn_t > 0.15 and self.like_badge_rect.contains(pos))
            ):
                self.toggle_wardrobe()
                event.accept()
                return
        event.ignore()

    def hideEvent(self, event: QtGui.QHideEvent) -> None:
        self.frame_timer.stop()
        self.fx_timer.stop()
        self.quota_timer.stop()
        super().hideEvent(event)

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        if self.cur_pixmaps and not self.frame_timer.isActive():
            self.frame_timer.start(self.cur_durations[self.frame_idx % len(self.cur_durations)])
        if not self.quota_timer.isActive():
            self.quota_timer.start()
        if self._pending_return_like and self.prefs.get("returnLikeEnabled", True):
            QtCore.QTimer.singleShot(2000, self._trigger_return_like)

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
        on_like_btn = self.like_badge_rect.adjusted(-4, -4, 4, 4).contains(pos)
        on_doll = self._hit_doll_pixel(pos)
        self.like_btn_hovered = on_like_btn

        if on_doll or (on_like_btn and (self.like_btn_t > 0.05 or self.like_burst_active)):
            self.like_hover_hide_timer.stop()
            if self.like_btn_target < 1.0:
                self.like_btn_target = 1.0
                self._ensure_fx_loop()
        elif not self.like_burst_active and self.like_btn_target > 0.0 and not self.like_hover_hide_timer.isActive():
            self.like_hover_hide_timer.start()

        want_hand = (
            self.hat_badge_rect.contains(pos)
            or self._hit_quota_pill(pos)
            or on_doll
            or (on_like_btn and self.like_btn_t > 0.15 and not self._is_like_on_cooldown())
            or (self.like_burst_active and self._hit_like_burst_zone(pos))
        )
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

    def _get_backdrop_pixmap(
        self, logical_w: int, logical_h: int, dark: bool, oid: str, dpr: float
    ) -> QtGui.QPixmap:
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
            outfit = self._current_outfit_dict()
            raw_rgb = outfit.get("auraRgb")
            if isinstance(raw_rgb, list) and len(raw_rgb) == 3:
                aura_rgb = (int(raw_rgb[0]), int(raw_rgb[1]), int(raw_rgb[2]))
            else:
                aura_rgb = (168, 156, 236)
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

    def _draw_thumbs_up_icon(
        self,
        painter: QtGui.QPainter,
        cx: float,
        cy: float,
        r: float,
        stroke: QtGui.QColor,
        fill: QtGui.QColor,
    ) -> None:
        painter.save()
        painter.translate(cx, cy)
        s = r / 10.0
        painter.scale(s, s)
        cuff = QtCore.QRectF(-7.2, -1.2, 3.6, 7.6)
        path = QtGui.QPainterPath()
        path.moveTo(-3.2, -1.2)
        path.lineTo(-0.4, -7.2)
        path.quadTo(1.2, -8.5, 2.3, -7.2)
        path.quadTo(3.0, -5.8, 2.0, -2.2)
        path.lineTo(5.6, -2.2)
        path.quadTo(7.4, -2.2, 7.0, -0.2)
        path.lineTo(6.1, 4.8)
        path.quadTo(5.6, 6.6, 3.6, 6.6)
        path.lineTo(-3.2, 6.6)
        path.closeSubpath()

        painter.setPen(
            QtGui.QPen(
                stroke,
                1.35,
                QtCore.Qt.PenStyle.SolidLine,
                QtCore.Qt.PenCapStyle.RoundCap,
                QtCore.Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.setBrush(fill)
        painter.drawPath(path)
        painter.drawRoundedRect(cuff, 1.4, 1.4)
        painter.restore()

    def _draw_four_point_star(
        self, painter: QtGui.QPainter, cx: float, cy: float, r: float, color: QtGui.QColor
    ) -> None:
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

        # 1. Cached studio backlight aura & soft grounding shadow (always locked to live sz for silky resize)
        if self.cur_pixmaps:
            pix = self.cur_pixmaps[self.frame_idx % len(self.cur_pixmaps)]
            dpr = max(1.0, float(pix.devicePixelRatio()))
            draw_w = sz
            draw_h = sz
            ox = (self.width() - draw_w) // 2
            oy = self._top_pad() + 2

            backdrop = self._get_backdrop_pixmap(
                draw_w, draw_h, dark, self.state.get("outfitId", "classic-witch"), dpr
            )
            painter.drawPixmap(0, 0, backdrop)

            # 1.5. Magical starlight summoning ring (Star-5 Chibi) or cute Q-bouncy 'duang' pop-in
            ent_scale_x = 1.0
            ent_scale_y = 1.0
            ent_dy = 0.0
            ent_opacity = 1.0
            if self.entrance_active:
                e_elap = max(0.0, now - self.entrance_start_ts)
                e_prog = min(1.0, e_elap / max(0.3, self.entrance_duration_sec))
                # Q-bouncy pop-in over first 0.50s: 0.40 -> 1.10 -> 0.98 -> 1.00
                pop_t = min(1.0, e_elap / 0.50)
                base_s = 1.0 - 0.60 * math.exp(-pop_t * 4.6) * math.cos(pop_t * math.pi * 2.5)
                stretch = 0.06 * math.sin(math.pi * min(1.0, pop_t * 2.2)) * math.exp(-pop_t * 2.4)
                ent_scale_x = base_s * (1.0 - stretch)
                ent_scale_y = base_s * (1.0 + stretch)
                ent_dy = -10.0 * math.sin(math.pi * min(1.0, e_elap / 0.56)) * math.exp(-e_elap * 1.8)
                ent_opacity = smootherstep(min(1.0, e_elap / 0.12))

                ring_alpha = math.sin(math.pi * min(1.0, e_prog)) * 0.88
                if ring_alpha > 0.02:
                    rcx = ox + draw_w * 0.50
                    rcy = oy + draw_h * 0.90
                    rrx = draw_w * (0.20 + 0.16 * smootherstep(min(1.0, e_elap / 0.42)))
                    rry = draw_h * (0.042 + 0.032 * smootherstep(min(1.0, e_elap / 0.42)))
                    painter.save()
                    painter.setOpacity(ring_alpha)
                    r_grad = QtGui.QRadialGradient(rcx, rcy, rrx)
                    r_grad.setColorAt(0.0, QtGui.QColor(246, 218, 148, 120))
                    r_grad.setColorAt(0.65, QtGui.QColor(202, 174, 246, 75))
                    r_grad.setColorAt(1.0, QtGui.QColor(202, 174, 246, 0))
                    painter.setPen(QtCore.Qt.PenStyle.NoPen)
                    painter.setBrush(r_grad)
                    painter.drawEllipse(QtCore.QPointF(rcx, rcy), rrx, rry)
                    painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                    painter.setPen(QtGui.QPen(QtGui.QColor(246, 214, 134, 220), 2.0, QtCore.Qt.PenStyle.DashLine))
                    painter.drawEllipse(QtCore.QPointF(rcx, rcy), rrx * 0.92, rry * 0.92)
                    painter.setPen(QtGui.QPen(QtGui.QColor(214, 190, 250, 200), 1.3))
                    painter.drawEllipse(QtCore.QPointF(rcx, rcy), rrx * 0.68, rry * 0.68)
                    painter.restore()
            elif self.pop_in_active:
                u = min(1.0, max(0.0, (now - self.pop_in_start_ts) / max(0.15, self.pop_in_duration_sec)))
                # Cute Q-bouncy 'duang' curve: 0.35 -> 1.11 (peak) -> 0.98 -> 1.00
                base_s = 1.0 - 0.65 * math.exp(-u * 4.5) * math.cos(u * math.pi * 2.5)
                stretch = 0.07 * math.sin(math.pi * min(1.0, u * 2.2)) * math.exp(-u * 2.4)
                ent_scale_x = base_s * (1.0 - stretch)
                ent_scale_y = base_s * (1.0 + stretch)
                ent_opacity = smootherstep(min(1.0, u / 0.14))

            # 2. Doll sprite with refined soft-plush spring + smootherstep zero-dip cross-dissolve
            dx, dy = 0.0, ent_dy
            if self.active_reaction:
                elapsed = max(0.0, now - self.reaction_start_ts)
                prog = min(1.0, elapsed / max(0.2, self.reaction_duration_sec))
                env = math.sin(math.pi * prog)
                if self.active_reaction == "happy":
                    dy = -6.2 * env * abs(math.sin(elapsed * 6.2))
                elif self.active_reaction == "eyeroll":
                    dx = 2.4 * env * math.sin(elapsed * 22.0) * math.exp(-elapsed * 1.1)
                elif self.active_reaction == "pout":
                    dx = 1.6 * env * math.sin(elapsed * 10.5)
                elif self.active_reaction == "shy":
                    dx = 1.8 * env * math.sin(elapsed * 5.5)
                elif self.active_reaction == "smug":
                    dy = -1.4 * env * math.sin(elapsed * 4.8)

            s_clamped = max(-0.75, min(0.95, self.squish_val))
            sx = (1.0 + 0.056 * s_clamped) * ent_scale_x
            sy = (1.0 - 0.062 * s_clamped) * ent_scale_y
            anchor_x = ox + draw_w * 0.50 + dx
            anchor_y = oy + draw_h * 0.91 + dy
            target_rect = QtCore.QRect(0, 0, draw_w, draw_h)

            painter.save()
            if ent_opacity < 0.999:
                painter.setOpacity(ent_opacity)
            painter.translate(anchor_x, anchor_y)
            if abs(self.tilt_deg) > 0.05:
                painter.rotate(self.tilt_deg)
            painter.scale(sx, sy)
            painter.translate(-draw_w * 0.50, -draw_h * 0.91)

            self._draw_accessories_overlay(painter, draw_w, draw_h, dpr, now, layer="back")
            if self.blend_active and self.prev_pixmap is not None:
                raw_t = (now - self.blend_start_ts) / max(0.05, self.blend_duration_sec)
                e = smootherstep(raw_t)
                out_alpha = max(0.0, 1.0 - e * e)
                painter.setOpacity(out_alpha)
                painter.drawPixmap(target_rect, self.prev_pixmap)
                painter.setOpacity(e)
                painter.drawPixmap(target_rect, pix)
                painter.setOpacity(1.0)
            else:
                painter.drawPixmap(target_rect, pix)
            self._draw_accessories_overlay(painter, draw_w, draw_h, dpr, now, layer="front")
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

        # 4. Miniature collapsible witch-hat floating badge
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

        # 4.5. Soft Lavender-Gold Plush Hover Like Button & 4.5s Circular Countdown Ring
        lt = smootherstep(self.like_btn_t)
        if lt > 0.01:
            on_cd = self._is_like_on_cooldown(now) and not self.like_burst_active
            lc = self.like_badge_rect.center()
            l_scale = (
                0.88
                + 0.12 * lt
                + (0.06 if (not on_cd and (self.like_btn_hovered or self.like_burst_active)) else 0.0)
            )
            painter.save()
            painter.setOpacity(lt * (0.42 if on_cd else 1.0))
            painter.translate(lc.x(), lc.y())
            painter.scale(l_scale, l_scale)
            painter.translate(-lc.x(), -lc.y())

            if not on_cd:
                glow_r = 25 if self.like_burst_active else 21
                lglow = QtGui.QRadialGradient(lc, glow_r)
                lglow.setColorAt(0.0, QtGui.QColor(242, 208, 134, 118 if self.like_burst_active else 82))
                lglow.setColorAt(0.6, QtGui.QColor(194, 166, 240, 42))
                lglow.setColorAt(1.0, QtGui.QColor(194, 166, 240, 0))
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(lglow)
                painter.drawEllipse(lc, glow_r, glow_r)

            l_grad = QtGui.QLinearGradient(self.like_badge_rect.topLeft(), self.like_badge_rect.bottomRight())
            if dark:
                l_grad.setColorAt(0.0, QtGui.QColor(56, 44, 86, 244))
                l_grad.setColorAt(1.0, QtGui.QColor(36, 28, 58, 244))
                rim_col = QtGui.QColor(238, 204, 132, 220)
                dash_col = QtGui.QColor(210, 188, 246, 175)
                icon_stroke = QtGui.QColor(246, 218, 152)
                icon_fill = QtGui.QColor(204, 180, 246, 235)
                num_col = QtGui.QColor(252, 232, 178)
            else:
                l_grad.setColorAt(0.0, QtGui.QColor(255, 253, 249, 250))
                l_grad.setColorAt(1.0, QtGui.QColor(242, 234, 252, 250))
                rim_col = QtGui.QColor(212, 174, 96, 230)
                dash_col = QtGui.QColor(168, 144, 212, 185)
                icon_stroke = QtGui.QColor(178, 136, 56)
                icon_fill = QtGui.QColor(246, 224, 164, 240)
                num_col = QtGui.QColor(92, 62, 138)

            painter.setBrush(l_grad)
            painter.setPen(QtGui.QPen(rim_col, 1.5))
            painter.drawEllipse(self.like_badge_rect)

            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.setPen(QtGui.QPen(dash_col, 1.0, QtCore.Qt.PenStyle.DashLine))
            painter.drawEllipse(self.like_badge_rect.adjusted(3, 3, -3, -3))

            if self.like_burst_active:
                remain = max(0.0, self.like_burst_end_ts - now)
                frac = max(0.0, min(1.0, remain / LIKE_BURST_SEC))
                arc_rect = QtCore.QRectF(self.like_badge_rect).adjusted(-3.5, -3.5, 3.5, 3.5)
                painter.setPen(
                    QtGui.QPen(
                        QtGui.QColor(210, 190, 244, 85),
                        2.8,
                        QtCore.Qt.PenStyle.SolidLine,
                        QtCore.Qt.PenCapStyle.RoundCap,
                    )
                )
                painter.drawEllipse(arc_rect)
                arc_grad = QtGui.QConicalGradient(arc_rect.center(), 90.0)
                arc_grad.setColorAt(0.0, QtGui.QColor("#F7DE9C"))
                arc_grad.setColorAt(0.5, QtGui.QColor("#CFAEF8"))
                arc_grad.setColorAt(1.0, QtGui.QColor("#F2C974"))
                painter.setPen(
                    QtGui.QPen(
                        QtGui.QBrush(arc_grad),
                        3.2,
                        QtCore.Qt.PenStyle.SolidLine,
                        QtCore.Qt.PenCapStyle.RoundCap,
                    )
                )
                painter.drawArc(arc_rect, 90 * 16, int(round(frac * 360.0 * 16)))

                cfont = QtGui.QFont("Segoe UI", 9.5, QtGui.QFont.Weight.Bold)
                painter.setFont(cfont)
                painter.setPen(num_col)
                painter.drawText(self.like_badge_rect, QtCore.Qt.AlignmentFlag.AlignCenter, str(self.like_burst_count))
            else:
                self._draw_thumbs_up_icon(painter, lc.x(), lc.y() + 0.5, 8.8, icon_stroke, icon_fill)
                self._draw_four_point_star(
                    painter,
                    self.like_badge_rect.right() - 2.5,
                    self.like_badge_rect.top() + 3.0,
                    3.6,
                    QtGui.QColor("#F3D184"),
                )

            painter.restore()

            if self.like_burst_active and self.cur_pixmaps:
                remain = max(0.0, self.like_burst_end_ts - now)
                frac = max(0.0, min(1.0, remain / LIKE_BURST_SEC))
                ring_rect = QtCore.QRectF(self.doll_bounds_rect).adjusted(6, 10, -6, -6)
                painter.save()
                painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                painter.setPen(QtGui.QPen(QtGui.QColor(238, 206, 136, 92), 1.8, QtCore.Qt.PenStyle.DashLine))
                painter.drawArc(ring_rect, 90 * 16, int(round(frac * 360.0 * 16)))
                painter.restore()

        # 4.8. Floating "+1" Lavender-Gold Like Texts with Micro Four-Point Stars
        if self.like_floaters:
            ffont = QtGui.QFont("Segoe UI", 11, QtGui.QFont.Weight.Bold)
            painter.setFont(ffont)
            for fl in self.like_floaters:
                age = (now - fl.born) / max(0.05, fl.life)
                if 0.0 <= age < 1.0:
                    alpha = smootherstep(min(1.0, age / 0.14)) * (
                        1.0 - smootherstep(max(0.0, (age - 0.55) / 0.45))
                    )
                    painter.save()
                    painter.setOpacity(max(0.0, min(1.0, alpha)))
                    painter.translate(fl.x, fl.y)
                    sc = fl.scale * (0.86 + 0.24 * math.sin(min(1.0, age * 2.2) * math.pi * 0.5))
                    painter.scale(sc, sc)
                    shadow_col = QtGui.QColor(34, 24, 58, 175) if dark else QtGui.QColor(112, 82, 160, 115)
                    painter.setPen(shadow_col)
                    painter.drawText(QtCore.QRectF(-17, -10, 36, 22), QtCore.Qt.AlignmentFlag.AlignCenter, fl.text)
                    painter.setPen(fl.color)
                    painter.drawText(QtCore.QRectF(-18, -11, 36, 22), QtCore.Qt.AlignmentFlag.AlignCenter, fl.text)
                    self._draw_four_point_star(painter, 15.0, -5.0, 4.2, fl.star_color)
                    painter.restore()

        # 5. Handcrafted double-stitched spoken / settlement / return-like bubble
        banner_opacity = 0.0
        if self.like_banner_kind:
            if now <= self.like_banner_until_ts:
                banner_opacity = smootherstep((now - self.like_banner_start_ts) / 0.18)
            else:
                banner_opacity = 1.0 - smootherstep((now - self.like_banner_until_ts) / 0.34)
            banner_opacity = max(0.0, min(1.0, banner_opacity))

        pill_text = ""
        pill_egg = False
        pill_opacity = 0.0
        is_like_banner = False
        if self.like_banner_kind and banner_opacity > 0.01:
            is_like_banner = True
            pill_opacity = banner_opacity
        elif self.reaction_label:
            pill_text = self.reaction_label
            pill_egg = self.reaction_is_egg
            pill_opacity = smootherstep((now - self.reaction_start_ts) / 0.18)
        elif self.label_fade_out_text:
            pill_text = self.label_fade_out_text
            pill_egg = self.label_fade_out_egg
            pill_opacity = 1.0 - smootherstep((now - self.label_fade_out_start_ts) / 0.24)

        if is_like_banner:
            painter.save()
            painter.setOpacity(pill_opacity)
            t_font = QtGui.QFont("Microsoft YaHei UI", 8.8, QtGui.QFont.Weight.Bold)
            b_font = QtGui.QFont("Microsoft YaHei UI", 8.2, QtGui.QFont.Weight.Medium)
            t_fm = QtGui.QFontMetrics(t_font)
            b_fm = QtGui.QFontMetrics(b_font)
            max_w = self.width() - 34
            t_rect = t_fm.boundingRect(
                0,
                0,
                max_w,
                36,
                QtCore.Qt.AlignmentFlag.AlignCenter | QtCore.Qt.TextFlag.TextWordWrap,
                self.like_banner_title,
            )
            if self.like_banner_body:
                b_rect = b_fm.boundingRect(
                    0,
                    0,
                    max_w,
                    48,
                    QtCore.Qt.AlignmentFlag.AlignCenter | QtCore.Qt.TextFlag.TextWordWrap,
                    self.like_banner_body,
                )
                bw = min(self.width() - 12, max(t_rect.width(), b_rect.width()) + 28)
                bh = max(44, t_rect.height() + b_rect.height() + 18)
            else:
                b_rect = QtCore.QRect()
                bw = min(self.width() - 12, t_rect.width() + 28)
                bh = max(29, t_rect.height() + 13)

            bx = (self.width() - bw) / 2.0
            head_top_y = (self._top_pad() + 2) + sz * self._current_head_top_ratio()
            base_by = max(4.0, head_top_y - bh - 12.0)
            by = base_by + (1.0 - pill_opacity) * 5.0
            rect = QtCore.QRectF(bx, by, bw, bh)

            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(18, 12, 34, 78) if dark else QtGui.QColor(88, 66, 122, 34))
            painter.drawRoundedRect(rect.translated(0.0, 2.5), 14.0, 14.0)

            lg = QtGui.QLinearGradient(rect.topLeft(), rect.bottomRight())
            if dark:
                lg.setColorAt(0.0, QtGui.QColor(54, 42, 84, 248))
                lg.setColorAt(1.0, QtGui.QColor(34, 26, 56, 248))
                outer_c = QtGui.QColor(238, 202, 128, 205)
                stitch_c = QtGui.QColor(214, 192, 248, 145)
                title_c = QtGui.QColor(250, 224, 158)
                body_c = QtGui.QColor(242, 236, 252)
            else:
                lg.setColorAt(0.0, QtGui.QColor(255, 253, 248, 252))
                lg.setColorAt(1.0, QtGui.QColor(244, 236, 252, 252))
                outer_c = QtGui.QColor(208, 168, 92, 215)
                stitch_c = QtGui.QColor(174, 148, 216, 155)
                title_c = QtGui.QColor(148, 102, 28)
                body_c = QtGui.QColor(56, 42, 84)

            painter.setBrush(lg)
            painter.setPen(QtGui.QPen(outer_c, 1.3))
            painter.drawRoundedRect(rect, 14.0, 14.0)

            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.setPen(QtGui.QPen(stitch_c, 1.0, QtCore.Qt.PenStyle.DashLine))
            painter.drawRoundedRect(rect.adjusted(2.5, 2.5, -2.5, -2.5), 11.5, 11.5)

            cx = rect.center().x()
            ty = rect.bottom() - 0.8
            tail_poly = QtGui.QPolygonF([
                QtCore.QPointF(cx - 5.5, ty),
                QtCore.QPointF(cx + 5.5, ty),
                QtCore.QPointF(cx, ty + 6.0),
            ])
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(lg)
            painter.drawPolygon(tail_poly)
            painter.setPen(QtGui.QPen(outer_c, 1.3))
            painter.drawLine(QtCore.QPointF(cx - 5.5, ty + 0.3), QtCore.QPointF(cx, ty + 6.0))
            painter.drawLine(QtCore.QPointF(cx + 5.5, ty + 0.3), QtCore.QPointF(cx, ty + 6.0))

            if self.like_banner_body:
                painter.setFont(t_font)
                painter.setPen(title_c)
                painter.drawText(
                    QtCore.QRectF(rect.left() + 10, rect.top() + 5, rect.width() - 20, t_rect.height() + 4),
                    QtCore.Qt.AlignmentFlag.AlignCenter,
                    self.like_banner_title,
                )
                painter.setFont(b_font)
                painter.setPen(body_c)
                painter.drawText(
                    QtCore.QRectF(
                        rect.left() + 10,
                        rect.top() + 8 + t_rect.height(),
                        rect.width() - 20,
                        b_rect.height() + 6,
                    ),
                    QtCore.Qt.AlignmentFlag.AlignCenter | QtCore.Qt.TextFlag.TextWordWrap,
                    self.like_banner_body,
                )
            else:
                painter.setFont(t_font)
                painter.setPen(title_c)
                painter.drawText(
                    rect.adjusted(10, 2, -10, -2),
                    QtCore.Qt.AlignmentFlag.AlignCenter,
                    self.like_banner_title,
                )
            painter.restore()
        elif pill_text and pill_opacity > 0.01:
            painter.save()
            painter.setOpacity(pill_opacity)
            font = QtGui.QFont("Microsoft YaHei UI", 8.5, QtGui.QFont.Weight.DemiBold)
            painter.setFont(font)
            fm = QtGui.QFontMetrics(font)
            max_text_w = self.width() - 32
            calc = fm.boundingRect(
                0,
                0,
                max_text_w,
                60,
                QtCore.Qt.AlignmentFlag.AlignCenter | QtCore.Qt.TextFlag.TextWordWrap,
                pill_text,
            )
            bw = min(self.width() - 10, calc.width() + 26)
            bh = max(27, calc.height() + 11)
            bx = (self.width() - bw) / 2.0
            head_top_y = (self._top_pad() + 2) + sz * self._current_head_top_ratio()
            base_by = max(4.0, head_top_y - bh - 12.0)
            by = base_by + (1.0 - pill_opacity) * 5.0
            rect = QtCore.QRectF(bx, by, bw, bh)

            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(12, 8, 26, 72) if dark else QtGui.QColor(56, 42, 84, 34))
            painter.drawRoundedRect(rect.translated(0.0, 2.5), 13.5, 13.5)

            g = QtGui.QLinearGradient(rect.topLeft(), rect.bottomLeft())
            if pill_egg:
                if dark:
                    g.setColorAt(0.0, QtGui.QColor(68, 30, 54, 246))
                    g.setColorAt(1.0, QtGui.QColor(46, 20, 38, 246))
                    outer_col = QtGui.QColor(245, 154, 180, 175)
                    stitch_col = QtGui.QColor(255, 190, 210, 135)
                    ink = QtGui.QColor(255, 222, 232)
                else:
                    g.setColorAt(0.0, QtGui.QColor(255, 248, 250, 250))
                    g.setColorAt(1.0, QtGui.QColor(252, 236, 241, 250))
                    outer_col = QtGui.QColor(186, 66, 102, 170)
                    stitch_col = QtGui.QColor(214, 118, 148, 140)
                    ink = QtGui.QColor(138, 32, 66)
            else:
                if dark:
                    g.setColorAt(0.0, QtGui.QColor(42, 34, 68, 244))
                    g.setColorAt(1.0, QtGui.QColor(26, 20, 44, 244))
                    outer_col = QtGui.QColor(198, 178, 234, 150)
                    stitch_col = QtGui.QColor(174, 156, 218, 120)
                    ink = QtGui.QColor(242, 238, 250)
                else:
                    g.setColorAt(0.0, QtGui.QColor(255, 253, 250, 250))
                    g.setColorAt(1.0, QtGui.QColor(246, 238, 231, 250))
                    outer_col = QtGui.QColor(176, 156, 206, 165)
                    stitch_col = QtGui.QColor(156, 136, 192, 135)
                    ink = QtGui.QColor(38, 31, 51)

            painter.setBrush(g)
            painter.setPen(QtGui.QPen(outer_col, 1.1))
            painter.drawRoundedRect(rect, 13.5, 13.5)

            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.setPen(QtGui.QPen(stitch_col, 1.0, QtCore.Qt.PenStyle.DashLine))
            painter.drawRoundedRect(rect.adjusted(2.5, 2.5, -2.5, -2.5), 11.0, 11.0)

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
            painter.drawText(
                rect.adjusted(10, 2, -10, -2),
                QtCore.Qt.AlignmentFlag.AlignCenter | QtCore.Qt.TextFlag.TextWordWrap,
                pill_text,
            )
            painter.restore()

        # 6. Click-revealed luxury Quota HUD pill
        parts = self._quota_compact_parts()
        q_alpha = self._quota_pill_opacity(now)
        if q_alpha > 0.01 and parts:
            painter.save()
            painter.setOpacity(q_alpha)
            slide_y = (1.0 - min(1.0, q_alpha / 0.96)) * 5.0
            qrect = QtCore.QRectF(self.quota_pill_rect).translated(0.0, slide_y)

            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(10, 6, 22, 76) if dark else QtGui.QColor(54, 38, 82, 34))
            painter.drawRoundedRect(qrect.translated(0.0, 2.0), 13.0, 13.0)

            qg = QtGui.QLinearGradient(qrect.topLeft(), qrect.bottomLeft())
            if dark:
                qg.setColorAt(0.0, QtGui.QColor(38, 30, 62, 238))
                qg.setColorAt(1.0, QtGui.QColor(22, 17, 38, 238))
                q_stroke = QtGui.QColor(194, 174, 232, 155)
                q_ink = QtGui.QColor(240, 236, 248)
                bar_track = QtGui.QColor(14, 10, 28, 190)
            else:
                qg.setColorAt(0.0, QtGui.QColor(255, 253, 250, 246))
                qg.setColorAt(1.0, QtGui.QColor(245, 238, 232, 246))
                q_stroke = QtGui.QColor(168, 148, 200, 170)
                q_ink = QtGui.QColor(40, 31, 56)
                bar_track = QtGui.QColor(222, 212, 234, 200)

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
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(tone)
                painter.drawEllipse(QtCore.QPointF(cx + 3.5, qrect.top() + 9.5), 3.0, 3.0)
                painter.setPen(q_ink)
                painter.drawText(
                    QtCore.QRectF(cx + 9.0, qrect.top() + 1.0, sw - 6.0, 16.0),
                    QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft,
                    f"{lbl} {pct}%",
                )
                bar_rect = QtCore.QRectF(cx + 2.0, qrect.bottom() - 6.0, sw - 8.0, 2.8)
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(bar_track)
                painter.drawRoundedRect(bar_rect, 1.4, 1.4)
                fill_w = max(2.0, bar_rect.width() * (max(0, min(100, pct)) / 100.0))
                painter.setBrush(tone)
                painter.drawRoundedRect(
                    QtCore.QRectF(bar_rect.left(), bar_rect.top(), fill_w, bar_rect.height()), 1.4, 1.4
                )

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
