#!/usr/bin/env python3
"""Tabbed stitched-felt wardrobe popup and custom plush UI controls for Fumo desktop pet."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6 import QtCore, QtGui, QtWidgets

from pet_core import (
    LOGO_SVG_PATH,
    compute_connection_status,
    format_age,
    format_star_badge,
    format_star_short,
    is_autostart_enabled,
    likes_for_star,
    next_decade_milestone,
    play_sound_async,
    quota_tone_hex,
    render_svg_icon,
    title_for_star,
)

if TYPE_CHECKING:
    from fumo_pet import FumoPetWindow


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
    """Handcrafted stitched-felt tabbed wardrobe drawer (常规 / 穿搭 / 设置)."""

    def __init__(self, pet: "FumoPetWindow") -> None:
        super().__init__(None)
        self.pet = pet
        self._outfit_menu_open = False
        self._acc_menu_open = False
        self._active_tab = 0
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

        # Compact 3-tab segmented switcher (常规 / 穿搭 / 设置)
        tab_track = QtWidgets.QFrame()
        tab_track.setObjectName("segTrack")
        tab_lay = QtWidgets.QHBoxLayout(tab_track)
        tab_lay.setContentsMargins(3, 3, 3, 3)
        tab_lay.setSpacing(3)
        self.tab_group = QtWidgets.QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self._tab_buttons: list[QtWidgets.QPushButton] = []
        for idx, label in enumerate(("常规", "穿搭", "设置")):
            btn = QtWidgets.QPushButton(label)
            btn.setObjectName("tabBtn")
            btn.setCheckable(True)
            btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(27)
            btn.setChecked(idx == 0)
            self.tab_group.addButton(btn, idx)
            self._tab_buttons.append(btn)
            tab_lay.addWidget(btn, 1)
        self.tab_group.idClicked.connect(self._switch_tab)
        lay.addWidget(tab_track)

        # Tab pages (visibility-switched directly in layout for tight auto-fit height)
        self._pages: list[QtWidgets.QWidget] = [
            self._build_general_page(),
            self._build_style_page(),
            self._build_settings_page(),
        ]
        for idx, page in enumerate(self._pages):
            page.setVisible(idx == 0)
            lay.addWidget(page)

        # Persistent bottom action row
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

    def _build_general_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        p_lay = QtWidgets.QVBoxLayout(page)
        p_lay.setContentsMargins(0, 0, 0, 0)
        p_lay.setSpacing(10)

        # Live Quota Card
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
        p_lay.addWidget(self.quota_card)

        # 5-Star Connection Card (Soft Lavender-Gold Plush)
        self.conn_card = QtWidgets.QFrame()
        self.conn_card.setObjectName("connCard")
        c_lay = QtWidgets.QVBoxLayout(self.conn_card)
        c_lay.setContentsMargins(12, 9, 12, 10)
        c_lay.setSpacing(5)

        c_hdr = QtWidgets.QHBoxLayout()
        c_hdr.setSpacing(6)
        self.lbl_conn_stars = QtWidgets.QLabel("☆☆☆☆☆")
        self.lbl_conn_stars.setObjectName("connStars")
        self.lbl_conn_title = QtWidgets.QLabel("初识同行者")
        self.lbl_conn_title.setObjectName("connTitle")
        self.lbl_conn_counts = QtWidgets.QLabel("送出 0 · 回赠 0")
        self.lbl_conn_counts.setObjectName("quotaMeta")
        c_hdr.addWidget(self.lbl_conn_stars)
        c_hdr.addWidget(self.lbl_conn_title)
        c_hdr.addStretch(1)
        c_hdr.addWidget(self.lbl_conn_counts)
        c_lay.addLayout(c_hdr)

        self.conn_bar = QtWidgets.QProgressBar()
        self.conn_bar.setObjectName("connBar")
        self.conn_bar.setRange(0, 1000)
        self.conn_bar.setValue(0)
        self.conn_bar.setTextVisible(False)
        self.conn_bar.setFixedHeight(6)
        c_lay.addWidget(self.conn_bar)

        self.lbl_conn_next = QtWidgets.QLabel("悬停玩偶点小赞按钮，开启 4.5 秒连击点赞")
        self.lbl_conn_next.setObjectName("quotaMeta")
        self.lbl_conn_next.setWordWrap(True)
        c_lay.addWidget(self.lbl_conn_next)
        p_lay.addWidget(self.conn_card)

        tip = QtWidgets.QLabel("轻点听台词并弹出额度；快速连戳 4 次触发翻白眼彩蛋，按住可安静拖动。")
        tip.setObjectName("tipLabel")
        tip.setWordWrap(True)
        p_lay.addWidget(tip)
        return page

    def _build_style_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        p_lay = QtWidgets.QVBoxLayout(page)
        p_lay.setContentsMargins(0, 0, 0, 0)
        p_lay.setSpacing(10)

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

        # Compact outfit dropdown trigger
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

        # Expandable outfit dropdown tray with bounded scroll for 7+ outfits
        self.outfit_dropdown = QtWidgets.QFrame()
        self.outfit_dropdown.setObjectName("dropdownMenu")
        self.outfit_dropdown.setVisible(False)
        out_drop_outer = QtWidgets.QVBoxLayout(self.outfit_dropdown)
        out_drop_outer.setContentsMargins(3, 3, 3, 3)
        out_drop_outer.setSpacing(0)

        self.outfit_scroll = QtWidgets.QScrollArea()
        self.outfit_scroll.setObjectName("dropdownScroll")
        self.outfit_scroll.setWidgetResizable(True)
        self.outfit_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.outfit_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.outfit_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.outfit_scroll.setMaximumHeight(228)

        self.outfit_container = QtWidgets.QWidget()
        self.outfit_container.setObjectName("dropdownScrollInner")
        self.outfit_box = QtWidgets.QVBoxLayout(self.outfit_container)
        self.outfit_box.setContentsMargins(2, 2, 2, 2)
        self.outfit_box.setSpacing(4)
        self.outfit_scroll.setWidget(self.outfit_container)
        out_drop_outer.addWidget(self.outfit_scroll)
        s_lay.addWidget(self.outfit_dropdown)

        # Collapsible Accessory Overlay Dropdown (Star 1 - Star 4 unlocks)
        acc_hdr = QtWidgets.QHBoxLayout()
        acc_hdr.addWidget(self._section_label("点缀外饰"))
        acc_hdr.addStretch(1)
        self.lbl_acc_unlock = QtWidgets.QLabel("已解锁 0/4")
        self.lbl_acc_unlock.setObjectName("quotaMeta")
        acc_hdr.addWidget(self.lbl_acc_unlock)
        s_lay.addLayout(acc_hdr)

        self.btn_acc_trigger = QtWidgets.QPushButton()
        self.btn_acc_trigger.setObjectName("dropdownTrigger")
        self.btn_acc_trigger.setFixedHeight(38)
        self.btn_acc_trigger.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        acc_trig_lay = QtWidgets.QHBoxLayout(self.btn_acc_trigger)
        acc_trig_lay.setContentsMargins(11, 0, 11, 0)
        acc_trig_lay.setSpacing(8)
        self.acc_dot = QtWidgets.QFrame()
        self.acc_dot.setFixedSize(10, 10)
        self.acc_dot.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_acc_active = QtWidgets.QLabel("未佩戴外饰")
        self.lbl_acc_active.setObjectName("dropdownMain")
        self.lbl_acc_active.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_acc_sub = QtWidgets.QLabel("")
        self.lbl_acc_sub.setObjectName("dropdownSub")
        self.lbl_acc_sub.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_acc_chevron = QtWidgets.QLabel("▾")
        self.lbl_acc_chevron.setObjectName("dropdownChevron")
        self.lbl_acc_chevron.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        acc_trig_lay.addWidget(self.acc_dot)
        acc_trig_lay.addWidget(self.lbl_acc_active)
        acc_trig_lay.addWidget(self.lbl_acc_sub, 1)
        acc_trig_lay.addWidget(self.lbl_acc_chevron)
        self.btn_acc_trigger.clicked.connect(self._toggle_acc_dropdown)
        s_lay.addWidget(self.btn_acc_trigger)

        self.acc_dropdown = QtWidgets.QFrame()
        self.acc_dropdown.setObjectName("dropdownMenu")
        self.acc_dropdown.setVisible(False)
        acc_drop_outer = QtWidgets.QVBoxLayout(self.acc_dropdown)
        acc_drop_outer.setContentsMargins(3, 3, 3, 3)
        acc_drop_outer.setSpacing(0)

        self.acc_scroll = QtWidgets.QScrollArea()
        self.acc_scroll.setObjectName("dropdownScroll")
        self.acc_scroll.setWidgetResizable(True)
        self.acc_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.acc_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.acc_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.acc_scroll.setMaximumHeight(220)

        self.acc_container = QtWidgets.QWidget()
        self.acc_container.setObjectName("dropdownScrollInner")
        self.acc_box = QtWidgets.QVBoxLayout(self.acc_container)
        self.acc_box.setContentsMargins(2, 2, 2, 2)
        self.acc_box.setSpacing(4)
        self.acc_scroll.setWidget(self.acc_container)
        acc_drop_outer.addWidget(self.acc_scroll)
        s_lay.addWidget(self.acc_dropdown)

        # Segmented toggles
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
        self.slider_size.setSingleStep(4)
        self.slider_size.setPageStep(16)
        self.slider_size.valueChanged.connect(self._on_size_slider_changed)
        self.slider_size.sliderReleased.connect(self._apply_size_slider)
        s_lay.addWidget(self.slider_size)

        p_lay.addWidget(self.style_card)
        return page

    def _build_settings_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        p_lay = QtWidgets.QVBoxLayout(page)
        p_lay.setContentsMargins(0, 0, 0, 0)
        p_lay.setSpacing(10)

        self.prefs_card = QtWidgets.QFrame()
        self.prefs_card.setObjectName("groupCard")
        c_lay = QtWidgets.QVBoxLayout(self.prefs_card)
        c_lay.setContentsMargins(12, 10, 12, 10)
        c_lay.setSpacing(6)

        row_mode = QtWidgets.QHBoxLayout()
        row_mode.addWidget(self._section_label("衣橱皮肤"))
        row_mode.addStretch(1)
        self.btn_dark = QtWidgets.QPushButton("深色")
        self.btn_light = QtWidgets.QPushButton("浅色")
        row_mode.addWidget(self._wrap_segmented(self.btn_dark, self.btn_light))
        self.btn_dark.clicked.connect(lambda: self.pet.update_shared_state(themeMode="dark"))
        self.btn_light.clicked.connect(lambda: self.pet.update_shared_state(themeMode="light"))
        c_lay.addLayout(row_mode)

        divider = QtWidgets.QFrame()
        divider.setObjectName("softDivider")
        divider.setFixedHeight(1)
        c_lay.addWidget(divider)

        self.chk_pure = PlushSwitch("纯净模式（隐藏壁纸，保留配色）")
        self.chk_pure.toggled.connect(lambda c: self.pet.update_shared_state(pureMode=c))
        c_lay.addWidget(self.chk_pure)

        self.chk_sound = PlushSwitch("互动与切换音效")
        self.chk_sound.toggled.connect(self.pet.set_sound_enabled)
        c_lay.addWidget(self.chk_sound)

        self.chk_return_like = PlushSwitch("定时主动回赞（每 30 分钟）")
        self.chk_return_like.toggled.connect(self.pet.set_return_like_enabled)
        c_lay.addWidget(self.chk_return_like)

        self.chk_quota_pill = PlushSwitch("底部额度胶囊常驻显示")
        self.chk_quota_pill.toggled.connect(self.pet.set_pin_quota_pill)
        c_lay.addWidget(self.chk_quota_pill)

        self.chk_follow = PlushSwitch("仅 Antigravity 在前台时显示")
        self.chk_follow.toggled.connect(self.pet.set_follow_antigravity)
        c_lay.addWidget(self.chk_follow)

        self.chk_autostart = PlushSwitch("开机自启（打开反重力自动出现）")
        self.chk_autostart.toggled.connect(self.pet.set_autostart)
        c_lay.addWidget(self.chk_autostart)

        self.chk_lock = PlushSwitch("锁定玩偶位置（防止误拖）")
        self.chk_lock.toggled.connect(self.pet.set_lock_position)
        c_lay.addWidget(self.chk_lock)

        self._switches = [
            self.chk_pure,
            self.chk_sound,
            self.chk_return_like,
            self.chk_quota_pill,
            self.chk_follow,
            self.chk_autostart,
            self.chk_lock,
        ]
        p_lay.addWidget(self.prefs_card)
        return page

    def _switch_tab(self, index: int) -> None:
        if index == self._active_tab or not (0 <= index < len(self._pages)):
            return
        play_sound_async("ui-switch.wav", self.pet._sound_on())
        self._collapse_dropdowns()
        self._active_tab = index
        if 0 <= index < len(self._tab_buttons):
            self._tab_buttons[index].setChecked(True)
        for idx, page in enumerate(self._pages):
            page.setVisible(idx == index)
        self._fit_height_and_reposition()

    def _collapse_dropdowns(self) -> None:
        if self._outfit_menu_open:
            self._outfit_menu_open = False
            self.outfit_dropdown.setVisible(False)
            self.lbl_outfit_chevron.setText("▾")
        if self._acc_menu_open:
            self._acc_menu_open = False
            self.acc_dropdown.setVisible(False)
            self.lbl_acc_chevron.setText("▾")

    def _fit_height_and_reposition(self) -> None:
        for widget in (
            self.outfit_dropdown,
            self.acc_dropdown,
            self.style_card,
            self._pages[self._active_tab],
            self.card,
            self,
        ):
            lay = widget.layout()
            if lay is not None:
                lay.invalidate()
                lay.activate()
            widget.updateGeometry()
        sh = self.sizeHint()
        if sh.isValid() and sh.height() > 0:
            self.resize(self.width(), sh.height())
        else:
            self.adjustSize()
        self.pet._reposition_wardrobe()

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
        if self._acc_menu_open:
            self._acc_menu_open = False
            self.acc_dropdown.setVisible(False)
            self.lbl_acc_chevron.setText("▾")
        self._outfit_menu_open = not self._outfit_menu_open
        self.outfit_dropdown.setVisible(self._outfit_menu_open)
        self.lbl_outfit_chevron.setText("▴" if self._outfit_menu_open else "▾")
        self._fit_height_and_reposition()

    def _toggle_acc_dropdown(self) -> None:
        play_sound_async("ui-switch.wav", self.pet._sound_on())
        if self._outfit_menu_open:
            self._outfit_menu_open = False
            self.outfit_dropdown.setVisible(False)
            self.lbl_outfit_chevron.setText("▾")
        self._acc_menu_open = not self._acc_menu_open
        self.acc_dropdown.setVisible(self._acc_menu_open)
        self.lbl_acc_chevron.setText("▴" if self._acc_menu_open else "▾")
        self._fit_height_and_reposition()

    def _toggle_accessory_item(self, acc_id: str) -> None:
        self.pet.toggle_accessory(acc_id)
        self._fit_height_and_reposition()

    def _clear_all_accessories(self) -> None:
        self.pet.clear_accessories()
        self._fit_height_and_reposition()

    def _select_outfit(self, oid: str, outfit: dict[str, Any]) -> None:
        self._outfit_menu_open = False
        self.outfit_dropdown.setVisible(False)
        self.lbl_outfit_chevron.setText("▾")
        cur_hat = bool(self.pet.state.get("hatOn", True))
        self.pet.update_shared_state(
            outfitId=oid,
            hatOn=cur_hat if outfit.get("supportsHatToggle") else bool(outfit.get("defaultHatOn", False)),
        )
        self._fit_height_and_reposition()

    def show_animated(self) -> None:
        self._collapse_dropdowns()
        if self.layout() is not None:
            self.layout().activate()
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

    def _on_size_slider_changed(self, value: int) -> None:
        self.lbl_size.setText(f"{value}px")
        self.pet.preview_doll_size(value)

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
        total_likes = int(prefs.get("totalLikes", 0))
        stars, _title, _prog, _need = compute_connection_status(total_likes)

        outfits = [o for o in self.pet.registry.get("outfits", []) if o.get("enabled", True)]
        unlocked_outfits = [o for o in outfits if stars >= int(o.get("unlockStars", 0))]
        cur_outfit = next(
            (o for o in unlocked_outfits if o["id"] == state.get("outfitId")),
            unlocked_outfits[0] if unlocked_outfits else (outfits[0] if outfits else None),
        )
        mode_key = "dark" if dark else "light"
        if state.get("pureMode"):
            pill_label = "纯净模式"
        else:
            pill_map = (cur_outfit or {}).get("pillLabel") or {}
            pill_label = pill_map.get(mode_key) or ("星夜绒布" if dark else "毛毡奶白")
        self.status_pill.setText(pill_label)
        self.apply_skin(dark)
        self.refresh_quota_section()
        self.refresh_connection_section()
        self.refresh_accessories_section()

        while self.outfit_box.count():
            item = self.outfit_box.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if len(unlocked_outfits) < len(outfits):
            self.lbl_outfit_count.setText(f"已解锁 {len(unlocked_outfits)}/{len(outfits)}")
        else:
            self.lbl_outfit_count.setText(f"{len(outfits)} 套可选")
        if cur_outfit:
            self.lbl_outfit_active.setText(cur_outfit.get("name", cur_outfit["id"]))
            sub = cur_outfit.get("subtitle", "")
            self.lbl_outfit_sub.setText(f"· {sub}" if sub else "")
            dot_col = cur_outfit.get("badgeColor", "#5A5299")
            self.outfit_dot.setStyleSheet(f"background: {dot_col}; border-radius: 5px;")

        for outfit in outfits:
            oid = outfit["id"]
            req_star = int(outfit.get("unlockStars", 0))
            unlocked = stars >= req_star
            active = unlocked and (oid == state.get("outfitId"))
            item_btn = QtWidgets.QPushButton()
            item_btn.setObjectName("dropdownItem")
            item_btn.setCheckable(True)
            item_btn.setChecked(active)
            item_btn.setEnabled(unlocked)
            item_btn.setFixedHeight(34)
            item_btn.setCursor(
                QtCore.Qt.CursorShape.PointingHandCursor
                if unlocked
                else QtCore.Qt.CursorShape.ForbiddenCursor
            )

            il = QtWidgets.QHBoxLayout(item_btn)
            il.setContentsMargins(9, 0, 10, 0)
            il.setSpacing(8)
            dot = QtWidgets.QFrame()
            dot.setFixedSize(9, 9)
            if unlocked:
                dot_border = "border: 1.5px solid rgba(255, 255, 255, 0.88);" if active else "border: none;"
                dot.setStyleSheet(
                    f"background: {outfit.get('badgeColor', '#5A5299')}; border-radius: 4.5px; {dot_border}"
                )
            else:
                dot.setStyleSheet("background: rgba(145, 134, 168, 0.42); border-radius: 4.5px;")
            dot.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

            name_lbl = QtWidgets.QLabel(outfit.get("name", oid))
            name_lbl.setObjectName(
                "dropItemTitleActive" if active else ("dropItemTitle" if unlocked else "dropItemLocked")
            )
            name_lbl.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

            if unlocked:
                sub_text = outfit.get("subtitle", "")
                mark_text = "✓" if active else (format_star_short(req_star) if req_star > 0 else "")
            else:
                need_likes = max(1, likes_for_star(req_star) - total_likes)
                sub_text = f"{format_star_short(req_star)} · 差 {need_likes} 赞"
                mark_text = "🔒"

            sub_lbl = QtWidgets.QLabel(sub_text)
            sub_lbl.setObjectName("dropItemSubActive" if active else "dropItemSub")
            sub_lbl.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            mark = QtWidgets.QLabel(mark_text)
            mark.setObjectName("dropItemTitleActive" if active else "dropItemSub")
            mark.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            il.addWidget(dot)
            il.addWidget(name_lbl)
            il.addWidget(sub_lbl, 1)
            il.addWidget(mark)

            if unlocked:
                item_btn.clicked.connect(lambda _=False, target=oid, o=outfit: self._select_outfit(target, o))
            self.outfit_box.addWidget(item_btn)

        outfit_content_h = len(outfits) * 38 + 6
        self.outfit_scroll.setFixedHeight(min(228, max(44, outfit_content_h)))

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
        interval_min = max(1, int(prefs.get("returnLikeIntervalMin", 30)))
        self.chk_return_like.label.setText(f"定时主动回赞（每 {interval_min} 分钟）")
        self.chk_return_like.setChecked(bool(prefs.get("returnLikeEnabled", True)))
        self.chk_quota_pill.setChecked(bool(prefs.get("pinQuotaPill", False)))
        self.chk_follow.setChecked(bool(prefs.get("followAntigravity", False)))
        self.chk_autostart.setChecked(is_autostart_enabled())
        self.chk_lock.setChecked(bool(prefs.get("lockPosition", False)))

    def refresh_accessories_section(self) -> None:
        prefs = self.pet.prefs
        total_likes = int(prefs.get("totalLikes", 0))
        stars, _title, _prog, _need = compute_connection_status(total_likes)
        accessories = list(self.pet.registry.get("accessories", []))
        equipped_set = set(prefs.get("equippedAccessories") or [])

        while self.acc_box.count():
            item = self.acc_box.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        unlocked_count = sum(1 for a in accessories if stars >= int(a.get("unlockStars", 0)))
        self.lbl_acc_unlock.setText(f"已解锁 {unlocked_count}/{len(accessories)}")

        active_objs = [
            a
            for a in accessories
            if a.get("id") in equipped_set and stars >= int(a.get("unlockStars", 0))
        ]
        if not active_objs:
            self.lbl_acc_active.setText("未佩戴外饰")
            self.lbl_acc_sub.setText(f"· {unlocked_count} 款可叠加" if unlocked_count else "· 升至 ★1 解锁")
            self.acc_dot.setStyleSheet("background: rgba(168, 152, 200, 0.45); border-radius: 5px;")
        elif len(active_objs) == 1:
            one = active_objs[0]
            self.lbl_acc_active.setText(one.get("name", one["id"]))
            self.lbl_acc_sub.setText("· 可继续叠加")
            self.acc_dot.setStyleSheet(f"background: {one.get('badgeColor', '#ECC36A')}; border-radius: 5px;")
        else:
            self.lbl_acc_active.setText(f"已佩戴 {len(active_objs)} 件")
            preview_names = "、".join(a.get("name", "") for a in active_objs[:2])
            if len(active_objs) > 2:
                preview_names += "…"
            self.lbl_acc_sub.setText(f"· {preview_names}")
            self.acc_dot.setStyleSheet("background: #ECC36A; border-radius: 5px;")

        for acc in accessories:
            aid = acc["id"]
            req_star = int(acc.get("unlockStars", 0))
            unlocked = stars >= req_star
            active = unlocked and (aid in equipped_set)

            btn = QtWidgets.QPushButton()
            btn.setObjectName("dropdownItem")
            btn.setCheckable(True)
            btn.setChecked(active)
            btn.setEnabled(unlocked)
            btn.setFixedHeight(34)
            btn.setCursor(
                QtCore.Qt.CursorShape.PointingHandCursor
                if unlocked
                else QtCore.Qt.CursorShape.ForbiddenCursor
            )

            il = QtWidgets.QHBoxLayout(btn)
            il.setContentsMargins(9, 0, 10, 0)
            il.setSpacing(8)
            dot = QtWidgets.QFrame()
            dot.setFixedSize(9, 9)
            if unlocked:
                dot_border = "border: 1.5px solid rgba(255, 255, 255, 0.88);" if active else "border: none;"
                dot.setStyleSheet(f"background: {acc.get('badgeColor', '#ECC36A')}; border-radius: 4.5px; {dot_border}")
            else:
                dot.setStyleSheet("background: rgba(145, 134, 168, 0.42); border-radius: 4.5px;")
            dot.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

            name_lbl = QtWidgets.QLabel(acc.get("name", aid))
            name_lbl.setObjectName(
                "dropItemTitleActive" if active else ("dropItemTitle" if unlocked else "dropItemLocked")
            )
            name_lbl.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

            if unlocked:
                sub_text = acc.get("subtitle", "")
                mark_text = "✓" if active else format_star_short(req_star)
            else:
                need_likes = max(1, likes_for_star(req_star) - total_likes)
                sub_text = f"{format_star_short(req_star)} · 差 {need_likes} 赞"
                mark_text = "🔒"

            sub_lbl = QtWidgets.QLabel(sub_text)
            sub_lbl.setObjectName("dropItemSubActive" if active else "dropItemSub")
            sub_lbl.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

            mark = QtWidgets.QLabel(mark_text)
            mark.setObjectName("dropItemTitleActive" if active else "dropItemSub")
            mark.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

            il.addWidget(dot)
            il.addWidget(name_lbl)
            il.addWidget(sub_lbl, 1)
            il.addWidget(mark)

            if unlocked:
                btn.clicked.connect(lambda _=False, target=aid: self._toggle_accessory_item(target))
            self.acc_box.addWidget(btn)

        if active_objs:
            btn_clear = QtWidgets.QPushButton("全部卸下")
            btn_clear.setObjectName("clearAccBtn")
            btn_clear.setFixedHeight(26)
            btn_clear.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            btn_clear.clicked.connect(self._clear_all_accessories)
            self.acc_box.addWidget(btn_clear)

        # Size the accessory scroll area tightly up to its max height so short lists stay compact
        row_count = len(accessories)
        content_h = row_count * 38 + (32 if active_objs else 0) + 6
        self.acc_scroll.setFixedHeight(min(220, max(44, content_h)))

    def refresh_connection_section(self) -> None:
        prefs = self.pet.prefs
        total_likes = int(prefs.get("totalLikes", 0))
        received_likes = int(prefs.get("receivedLikes", 0))
        stars, title, progress, need_next = compute_connection_status(total_likes)
        self.lbl_conn_stars.setText(format_star_badge(stars))
        self.lbl_conn_title.setText(title)
        self.lbl_conn_counts.setText(f"送出 {total_likes} · 回赠 {received_likes}")
        self.conn_bar.setValue(int(round(progress * 1000)))

        next_star = stars + 1
        if stars < 5:
            next_acc = next(
                (a for a in self.pet.registry.get("accessories", []) if int(a.get("unlockStars", 0)) == next_star),
                None,
            )
            next_outfit = next(
                (
                    o
                    for o in self.pet.registry.get("outfits", [])
                    if o.get("enabled", True) and int(o.get("unlockStars", 0)) == next_star
                ),
                None,
            )
            reward = next_acc or next_outfit
            if reward:
                self.lbl_conn_next.setText(f"距离 {format_star_short(next_star)} 解锁「{reward['name']}」还差 {need_next} 赞")
            else:
                self.lbl_conn_next.setText(f"距离 {format_star_short(next_star)} 还差 {need_next} 赞 · 悬停左上角小赞连击")
        else:
            mile_star = next_decade_milestone(stars)
            mile_acc = next(
                (a for a in self.pet.registry.get("accessories", []) if int(a.get("unlockStars", 0)) == mile_star),
                None,
            )
            reward_txt = "全新称号与外饰" if mile_acc else "全新称号"
            if next_star == mile_star:
                self.lbl_conn_next.setText(f"距 {format_star_short(mile_star)} 领取{reward_txt}还差 {need_next} 赞")
            else:
                self.lbl_conn_next.setText(
                    f"距 {format_star_short(next_star)} 差 {need_next} 赞 · {format_star_short(mile_star)} 领{reward_txt}"
                )

    def apply_skin(self, dark: bool) -> None:
        outfits = self.pet.registry.get("outfits", [])
        cur_outfit = next(
            (o for o in outfits if o.get("id") == self.pet.state.get("outfitId")),
            outfits[0] if outfits else {},
        )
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

        conn_bg = (
            "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(56, 44, 88, 0.72), stop:1 rgba(40, 32, 62, 0.76))"
            if dark
            else "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FFFDF9, stop:1 #F5EEFA)"
        )
        conn_border = "rgba(232, 198, 122, 0.58)" if dark else "#D8BA74"
        conn_star_col = "#F2D28B" if dark else "#C2922E"
        conn_title_col = "#EFE8FA" if dark else "#4E3A78"
        conn_bar_bg = "rgba(18, 13, 34, 0.85)" if dark else "#EAE0F4"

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
            QFrame#connCard {{
                background: {conn_bg};
                border: 1.2px dashed {conn_border};
                border-radius: 14px;
            }}
            QFrame#softDivider {{
                background: {subtle_border};
                border: none;
            }}
            QLabel#connStars {{
                color: {conn_star_col};
                font-size: 13px;
                font-weight: 700;
                letter-spacing: 1px;
            }}
            QLabel#connTitle {{
                color: {conn_title_col};
                font-size: 11.5px;
                font-weight: 700;
            }}
            QProgressBar#connBar {{
                background: {conn_bar_bg};
                border: none;
                border-radius: 3px;
            }}
            QProgressBar#connBar::chunk {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #B59CF0, stop:0.55 #D9B7F5, stop:1 #ECC97B);
                border-radius: 3px;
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
            QScrollArea#dropdownScroll, QWidget#dropdownScrollInner {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                width: 6px;
                background: transparent;
                margin: 2px 0;
            }}
            QScrollBar::handle:vertical {{
                background: {border};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0;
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
            QLabel#dropItemLocked {{ color: {muted}; font-size: 11.5px; font-weight: 500; }}
            QLabel#dropItemSub {{ color: {muted}; font-size: 10px; }}
            QLabel#dropItemTitleActive {{ color: {accent_ink}; font-size: 11.5px; font-weight: 700; }}
            QLabel#dropItemSubActive {{ color: {accent_ink}; font-size: 10px; }}
            QPushButton#clearAccBtn {{
                border: 1px dashed {subtle_border};
                background: transparent;
                color: {muted};
                border-radius: 8px;
                font-size: 10.5px;
                font-weight: 600;
            }}
            QPushButton#clearAccBtn:hover {{
                background: {btn_hover};
                color: {ink};
                border-color: {accent};
            }}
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
            QPushButton#tabBtn {{
                border: none; background: transparent; color: {muted};
                border-radius: 7px; padding: 0 8px; font-size: 11.5px; font-weight: 600;
            }}
            QPushButton#tabBtn:hover {{ color: {ink}; background: {btn_hover}; }}
            QPushButton#tabBtn:checked {{ background: {accent}; color: {accent_ink}; }}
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
