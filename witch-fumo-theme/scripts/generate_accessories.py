#!/usr/bin/env python3
"""Generate handcrafted painterly-vector transparent PNG accessories for Witch Fumo desktop pet.

Outputs 320x320 crisp 4x-supersampled transparent PNG sprites under assets/accessories/:
  - star-hairpin.png      (Star 1 unlock: bangs side star hairpin)
  - mini-crown.png        (Star 2 unlock: tilted gilded royal mini crown)
  - stardust-halo.png     (Star 3 unlock: hovering champagne-gold & lavender star halo)
  - floating-grimoire.png (Star 4 unlock: hovering open starlight travel grimoire)
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageFilter
from PySide6 import QtCore, QtGui, QtWidgets

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = PLUGIN_ROOT / "assets" / "accessories"

CANVAS = 1024  # 4x supersampling canvas
OUT_PX = 320   # crisp compact runtime PNG


def _new_qimage(size: int = CANVAS) -> QtGui.QImage:
    img = QtGui.QImage(size, size, QtGui.QImage.Format.Format_RGBA8888)
    img.fill(QtCore.Qt.GlobalColor.transparent)
    return img


def _qimage_to_pil(qimg: QtGui.QImage) -> Image.Image:
    ptr = qimg.constBits()
    raw = bytes(ptr)
    return Image.frombytes("RGBA", (qimg.width(), qimg.height()), raw, "raw", "RGBA")


def _add_soft_shadow(pil_img: Image.Image, offset: tuple[int, int], radius: float, color: tuple[int, int, int, int]) -> Image.Image:
    """Composite a soft painterly contact shadow beneath a transparent RGBA sprite."""
    alpha = pil_img.split()[3]
    shadow_layer = Image.new("RGBA", pil_img.size, (0, 0, 0, 0))
    solid = Image.new("RGBA", pil_img.size, color)
    shadow_mask = alpha.point(lambda a: int(a * (color[3] / 255.0)))
    solid.putalpha(shadow_mask)
    shadow_layer.paste(solid, offset)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=radius))
    return Image.alpha_composite(shadow_layer, pil_img)


def _add_soft_glow(pil_img: Image.Image, radius: float, color: tuple[int, int, int, int]) -> Image.Image:
    """Composite a soft ambient glow beneath a luminous sprite."""
    alpha = pil_img.split()[3]
    glow = Image.new("RGBA", pil_img.size, color)
    glow_mask = alpha.point(lambda a: int(a * (color[3] / 255.0)))
    glow.putalpha(glow_mask)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=radius))
    return Image.alpha_composite(glow, pil_img)


def _star_path(cx: float, cy: float, r_outer: float, r_inner: float | None = None, points: int = 4) -> QtGui.QPainterPath:
    ri = r_inner if r_inner is not None else r_outer * 0.28
    path = QtGui.QPainterPath()
    for i in range(points * 2):
        ang = -math.pi / 2.0 + i * math.pi / points
        r = r_outer if (i % 2 == 0) else ri
        px = cx + math.cos(ang) * r
        py = cy + math.sin(ang) * r
        if i == 0:
            path.moveTo(px, py)
        else:
            path.lineTo(px, py)
    path.closeSubpath()
    return path


def _draw_four_star(
    p: QtGui.QPainter,
    cx: float,
    cy: float,
    r: float,
    fill: QtGui.QBrush | QtGui.QColor,
    stroke: QtGui.QColor | None = None,
    stroke_w: float = 0.0,
    inner_ratio: float = 0.30,
) -> None:
    path = _star_path(cx, cy, r, r * inner_ratio, points=4)
    p.setBrush(fill)
    if stroke and stroke_w > 0:
        p.setPen(QtGui.QPen(stroke, stroke_w, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    else:
        p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.drawPath(path)


def render_star_hairpin() -> Image.Image:
    """Render Star 1: Gilded lavender enamel four-point star hairpin with pearl accents."""
    img = _new_qimage()
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    ink = QtGui.QColor("#4C3526")

    # 1. Hairpin double-bar metallic gold clip extending to the right
    bar_grad = QtGui.QLinearGradient(340, 420, 890, 600)
    bar_grad.setColorAt(0.0, QtGui.QColor("#FFF2C9"))
    bar_grad.setColorAt(0.45, QtGui.QColor("#E8C16E"))
    bar_grad.setColorAt(0.85, QtGui.QColor("#C69540"))
    bar_grad.setColorAt(1.0, QtGui.QColor("#F3D792"))

    # Lower clip prong (slightly darker recessed gold)
    p.setPen(QtGui.QPen(ink, 14, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(QtGui.QColor("#B9893A"))
    lower_bar = QtGui.QPainterPath()
    lower_bar.addRoundedRect(QtCore.QRectF(365, 535, 485, 52), 26, 26)
    p.drawPath(lower_bar)

    # Upper main clip bar
    p.setBrush(bar_grad)
    upper_bar = QtGui.QPainterPath()
    upper_bar.addRoundedRect(QtCore.QRectF(330, 456, 540, 88), 44, 44)
    p.drawPath(upper_bar)

    # Recessed lavender enamel inlay strip inside the gold clip
    inlay_grad = QtGui.QLinearGradient(420, 474, 830, 526)
    inlay_grad.setColorAt(0.0, QtGui.QColor("#D5C1FA"))
    inlay_grad.setColorAt(0.55, QtGui.QColor("#9D82DA"))
    inlay_grad.setColorAt(1.0, QtGui.QColor("#7D63BD"))
    p.setPen(QtGui.QPen(QtGui.QColor("#6E4F28"), 8))
    p.setBrush(inlay_grad)
    p.drawRoundedRect(QtCore.QRectF(425, 476, 408, 48), 24, 24)

    # Specular highlight stroke along enamel strip
    p.setPen(QtGui.QPen(QtGui.QColor(255, 250, 255, 175), 9, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
    p.drawLine(QtCore.QPointF(452, 490), QtCore.QPointF(792, 490))

    # Tiny cream pearls seated on the right clip tail
    for px, py, pr in ((745, 500, 22), (802, 500, 17)):
        pg = QtGui.QRadialGradient(px - pr * 0.3, py - pr * 0.3, pr * 1.3)
        pg.setColorAt(0.0, QtGui.QColor("#FFFFFF"))
        pg.setColorAt(0.55, QtGui.QColor("#F7ECFF"))
        pg.setColorAt(1.0, QtGui.QColor("#C8B5DF"))
        p.setPen(QtGui.QPen(ink, 10))
        p.setBrush(pg)
        p.drawEllipse(QtCore.QPointF(px, py), pr, pr)

    # 2. Hero sculpted four-point star emblem on left end of clip
    scx, scy = 338.0, 498.0
    # Soft back gold star frame
    star_gold = QtGui.QLinearGradient(scx - 180, scy - 190, scx + 170, scy + 190)
    star_gold.setColorAt(0.0, QtGui.QColor("#FFF8DD"))
    star_gold.setColorAt(0.35, QtGui.QColor("#F2CD78"))
    star_gold.setColorAt(0.75, QtGui.QColor("#C8953C"))
    star_gold.setColorAt(1.0, QtGui.QColor("#F6DC97"))
    _draw_four_star(p, scx, scy, 212.0, star_gold, stroke=ink, stroke_w=16.0, inner_ratio=0.36)

    # Diagonal secondary mini gold rays behind center
    p.save()
    p.translate(scx, scy)
    p.rotate(45.0)
    _draw_four_star(p, 0, 0, 118.0, star_gold, stroke=ink, stroke_w=12.0, inner_ratio=0.38)
    p.restore()

    # Inner faceted lavender crystal star
    gem_grad = QtGui.QRadialGradient(scx - 24, scy - 28, 145)
    gem_grad.setColorAt(0.0, QtGui.QColor("#F7EEFF"))
    gem_grad.setColorAt(0.35, QtGui.QColor("#C8B0FA"))
    gem_grad.setColorAt(0.78, QtGui.QColor("#8468C9"))
    gem_grad.setColorAt(1.0, QtGui.QColor("#5C439E"))
    _draw_four_star(p, scx, scy, 134.0, gem_grad, stroke=QtGui.QColor("#5B3F8A"), stroke_w=9.0, inner_ratio=0.38)

    # Center warm gold bezel + glowing star dot
    p.setPen(QtGui.QPen(ink, 8))
    p.setBrush(QtGui.QColor("#FFF3CD"))
    p.drawEllipse(QtCore.QPointF(scx, scy), 26, 26)

    # Crisp specular sparkle dots on star
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(QtGui.QColor(255, 255, 255, 235))
    p.drawEllipse(QtCore.QPointF(scx - 10, scy - 11), 9, 9)
    _draw_four_star(p, scx + 84, scy - 105, 34.0, QtGui.QColor("#FFF8E1"), inner_ratio=0.25)

    p.end()
    pil = _qimage_to_pil(img)
    pil = _add_soft_shadow(pil, offset=(8, 18), radius=18.0, color=(42, 26, 58, 115))
    return pil.resize((OUT_PX, OUT_PX), Image.Resampling.LANCZOS)


def render_mini_crown() -> Image.Image:
    """Render Star 2: Plush-style gilded royal mini crown with royal-plum velvet cushion & amethyst gem."""
    img = _new_qimage()
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    ink = QtGui.QColor("#4D3520")

    # 1. Back rim of crown (dark antique gold depth)
    back_rim = QtGui.QPainterPath()
    back_rim.moveTo(215, 625)
    back_rim.quadTo(512, 540, 809, 625)
    back_rim.lineTo(790, 680)
    back_rim.quadTo(512, 600, 234, 680)
    back_rim.closeSubpath()
    p.setPen(QtGui.QPen(ink, 14, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(QtGui.QColor("#8C6226"))
    p.drawPath(back_rim)

    # 2. Puffy royal-plum velvet cushion dome inside the crown
    velvet = QtGui.QRadialGradient(460, 440, 290)
    velvet.setColorAt(0.0, QtGui.QColor("#8E6DC4"))
    velvet.setColorAt(0.45, QtGui.QColor("#5B3F8E"))
    velvet.setColorAt(0.85, QtGui.QColor("#38245C"))
    velvet.setColorAt(1.0, QtGui.QColor("#251740"))
    dome = QtGui.QPainterPath()
    dome.moveTo(238, 635)
    dome.cubicTo(245, 365, 420, 325, 512, 330)
    dome.cubicTo(604, 325, 779, 365, 786, 635)
    dome.quadTo(512, 700, 238, 635)
    dome.closeSubpath()
    p.setPen(QtGui.QPen(ink, 14))
    p.setBrush(velvet)
    p.drawPath(dome)

    # Subtle plush felt highlight & vertical velvet seams on dome
    p.setPen(QtGui.QPen(QtGui.QColor(225, 200, 255, 75), 10, QtCore.Qt.PenStyle.DashLine, QtCore.Qt.PenCapStyle.RoundCap))
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.drawArc(QtCore.QRectF(330, 355, 364, 300), 25 * 16, 130 * 16)

    # 3. Sculpted 5-peak gilded front coronet body
    gold = QtGui.QLinearGradient(170, 260, 850, 760)
    gold.setColorAt(0.0, QtGui.QColor("#FFF6D2"))
    gold.setColorAt(0.28, QtGui.QColor("#F3CE76"))
    gold.setColorAt(0.55, QtGui.QColor("#DCAB4A"))
    gold.setColorAt(0.82, QtGui.QColor("#F6DA8D"))
    gold.setColorAt(1.0, QtGui.QColor("#B6822E"))

    crown = QtGui.QPainterPath()
    crown.moveTo(222, 695)
    # Left outer flare up to peak 1
    crown.cubicTo(192, 575, 168, 455, 178, 368)
    # Dip 1
    crown.cubicTo(240, 442, 286, 488, 325, 472)
    # Peak 2
    crown.cubicTo(352, 412, 366, 344, 378, 294)
    # Dip 2
    crown.cubicTo(418, 382, 452, 428, 468, 422)
    # Center highest peak (peak 3)
    crown.cubicTo(486, 352, 500, 268, 512, 224)
    crown.cubicTo(524, 268, 538, 352, 556, 422)
    # Dip 3
    crown.cubicTo(572, 428, 606, 382, 646, 294)
    # Peak 4
    crown.cubicTo(658, 344, 672, 412, 699, 472)
    # Dip 4
    crown.cubicTo(738, 488, 784, 442, 846, 368)
    # Peak 5 down right outer flare
    crown.cubicTo(856, 455, 832, 575, 802, 695)
    # Curved base band bottom
    crown.quadTo(512, 792, 222, 695)
    crown.closeSubpath()

    p.setPen(QtGui.QPen(ink, 16, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(gold)
    p.drawPath(crown)

    # Inner bevel metallic sheen along upper peaks
    p.setPen(QtGui.QPen(QtGui.QColor(255, 250, 232, 165), 10, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.drawLine(QtCore.QPointF(512, 262), QtCore.QPointF(484, 418))
    p.drawLine(QtCore.QPointF(382, 326), QtCore.QPointF(352, 475))
    p.drawLine(QtCore.QPointF(196, 405), QtCore.QPointF(238, 610))

    # 4. Embossed lower crown band with plush stitched border
    band_grad = QtGui.QLinearGradient(210, 620, 814, 760)
    band_grad.setColorAt(0.0, QtGui.QColor("#FFEFAF"))
    band_grad.setColorAt(0.5, QtGui.QColor("#E3B452"))
    band_grad.setColorAt(1.0, QtGui.QColor("#B8842D"))
    band = QtGui.QPainterPath()
    band.moveTo(212, 632)
    band.quadTo(512, 725, 812, 632)
    band.lineTo(802, 706)
    band.quadTo(512, 802, 222, 706)
    band.closeSubpath()
    p.setPen(QtGui.QPen(ink, 15, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(band_grad)
    p.drawPath(band)

    # Fine golden cord stitch line across band
    stitch = QtGui.QPainterPath()
    stitch.moveTo(232, 668)
    stitch.quadTo(512, 756, 792, 668)
    p.setPen(QtGui.QPen(QtGui.QColor(255, 245, 210, 175), 6, QtCore.Qt.PenStyle.DashLine, QtCore.Qt.PenCapStyle.RoundCap))
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.drawPath(stitch)

    # 5. Pearl & gold finial orbs atop the 5 crown peaks
    finials = [
        (178, 344, 30, False),
        (378, 270, 33, False),
        (512, 194, 42, True),
        (646, 270, 33, False),
        (846, 344, 30, False),
    ]
    for fx, fy, fr, is_main in finials:
        fg = QtGui.QRadialGradient(fx - fr * 0.32, fy - fr * 0.32, fr * 1.35)
        if is_main:
            fg.setColorAt(0.0, QtGui.QColor("#FFFFFF"))
            fg.setColorAt(0.35, QtGui.QColor("#FFF0B8"))
            fg.setColorAt(0.85, QtGui.QColor("#DFB04C"))
            fg.setColorAt(1.0, QtGui.QColor("#A37322"))
        else:
            fg.setColorAt(0.0, QtGui.QColor("#FFFFFF"))
            fg.setColorAt(0.50, QtGui.QColor("#FAF1FF"))
            fg.setColorAt(1.0, QtGui.QColor("#CBB7E3"))
        p.setPen(QtGui.QPen(ink, 13))
        p.setBrush(fg)
        p.drawEllipse(QtCore.QPointF(fx, fy), fr, fr)

    # 6. Center faceted lavender-amethyst oval gem + side teal & rose jewels on band
    cx, cy = 512.0, 568.0
    # Gold bezel
    p.setPen(QtGui.QPen(ink, 12))
    p.setBrush(QtGui.QColor("#F7DC91"))
    p.drawEllipse(QtCore.QPointF(cx, cy), 56, 72)

    gem_g = QtGui.QRadialGradient(cx - 16, cy - 22, 74)
    gem_g.setColorAt(0.0, QtGui.QColor("#F9F0FF"))
    gem_g.setColorAt(0.35, QtGui.QColor("#C6ACFB"))
    gem_g.setColorAt(0.75, QtGui.QColor("#7D5FC4"))
    gem_g.setColorAt(1.0, QtGui.QColor("#4C328D"))
    p.setPen(QtGui.QPen(QtGui.QColor("#4A317F"), 8))
    p.setBrush(gem_g)
    p.drawEllipse(QtCore.QPointF(cx, cy), 42, 56)

    # Facet highlight
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(QtGui.QColor(255, 255, 255, 225))
    p.drawEllipse(QtCore.QPointF(cx - 13, cy - 22), 12, 18)

    # Side jewels on crown band
    for jx, jy, jcol in (
        (348, 686, ("#E8FFF9", "#7AD0C6", "#2A7A74")),
        (512, 714, ("#FFF2FA", "#F5A6C6", "#B44572")),
        (676, 686, ("#E8FFF9", "#7AD0C6", "#2A7A74")),
    ):
        p.setPen(QtGui.QPen(ink, 10))
        p.setBrush(QtGui.QColor("#FCE4A2"))
        p.drawEllipse(QtCore.QPointF(jx, jy), 26, 26)
        jg = QtGui.QRadialGradient(jx - 6, jy - 6, 22)
        jg.setColorAt(0.0, QtGui.QColor(jcol[0]))
        jg.setColorAt(0.55, QtGui.QColor(jcol[1]))
        jg.setColorAt(1.0, QtGui.QColor(jcol[2]))
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(jg)
        p.drawEllipse(QtCore.QPointF(jx, jy), 18, 18)

    # Tiny twinkle above main crown peak
    _draw_four_star(p, 586, 178, 38.0, QtGui.QColor("#FFF6D6"), inner_ratio=0.24)

    p.end()
    pil = _qimage_to_pil(img)
    pil = _add_soft_shadow(pil, offset=(0, 22), radius=20.0, color=(36, 22, 54, 125))
    return pil.resize((OUT_PX, OUT_PX), Image.Resampling.LANCZOS)


def render_stardust_halo() -> Image.Image:
    """Render Star 3: Ethereal hovering champagne-gold & soft-lavender celestial star halo."""
    img = _new_qimage()
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    cx, cy = 512.0, 520.0
    rx, ry = 372.0, 108.0

    # 1. Outer soft pastel-lavender secondary orbit arc (dashed thread feel)
    orbit_rect = QtCore.QRectF(cx - rx * 1.07, cy - ry * 1.18, rx * 2.14, ry * 2.36)
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.setPen(QtGui.QPen(QtGui.QColor(210, 186, 250, 185), 9, QtCore.Qt.PenStyle.DashLine, QtCore.Qt.PenCapStyle.RoundCap))
    p.drawEllipse(orbit_rect)

    # 2. Main warm champagne-gold luminous ring with subtle plum outer contour for daylight legibility
    ring_rect = QtCore.QRectF(cx - rx, cy - ry, rx * 2.0, ry * 2.0)
    # Soft warm-bronze rim outline for clarity on light wallpaper too
    p.setPen(QtGui.QPen(QtGui.QColor(112, 82, 42, 165), 34, QtCore.Qt.PenStyle.SolidLine))
    p.drawEllipse(ring_rect)

    ring_grad = QtGui.QLinearGradient(cx - rx, cy - ry, cx + rx, cy + ry)
    ring_grad.setColorAt(0.0, QtGui.QColor("#FFF8DD"))
    ring_grad.setColorAt(0.28, QtGui.QColor("#F4D284"))
    ring_grad.setColorAt(0.55, QtGui.QColor("#E0C4FA"))
    ring_grad.setColorAt(0.82, QtGui.QColor("#F4D284"))
    ring_grad.setColorAt(1.0, QtGui.QColor("#FFF7DA"))
    p.setPen(QtGui.QPen(QtGui.QBrush(ring_grad), 22, QtCore.Qt.PenStyle.SolidLine))
    p.drawEllipse(ring_rect)

    # Bright inner silk highlight
    p.setPen(QtGui.QPen(QtGui.QColor(255, 253, 245, 220), 7, QtCore.Qt.PenStyle.SolidLine))
    p.drawEllipse(ring_rect)

    # 3. Scattered floating stardust beads along the ring
    beads = [
        (215, 468, 12, "#FFF7DF"),
        (320, 424, 9, "#DFCAFF"),
        (695, 428, 11, "#FFF7DF"),
        (838, 492, 13, "#E0C8FF"),
        (742, 606, 10, "#F6DA93"),
        (366, 616, 11, "#E2CCFF"),
        (170, 560, 9, "#F6DA93"),
    ]
    for bx, by, br, bhex in beads:
        p.setPen(QtGui.QPen(QtGui.QColor(102, 76, 46, 150), 5))
        p.setBrush(QtGui.QColor(bhex))
        p.drawEllipse(QtCore.QPointF(bx, by), br, br)

    # 4. Prominent four-point stars mounted cleanly around the halo
    # Hero warm-gold star (front-left)
    s1_grad = QtGui.QRadialGradient(256, 594, 92)
    s1_grad.setColorAt(0.0, QtGui.QColor("#FFFFFF"))
    s1_grad.setColorAt(0.4, QtGui.QColor("#FCE29D"))
    s1_grad.setColorAt(1.0, QtGui.QColor("#D5A443"))
    _draw_four_star(p, 256, 594, 92.0, s1_grad, stroke=QtGui.QColor("#6E4F26"), stroke_w=10.0, inner_ratio=0.28)

    # Secondary lavender star (upper-right)
    s2_grad = QtGui.QRadialGradient(786, 452, 78)
    s2_grad.setColorAt(0.0, QtGui.QColor("#FFFFFF"))
    s2_grad.setColorAt(0.45, QtGui.QColor("#DCC5FF"))
    s2_grad.setColorAt(1.0, QtGui.QColor("#9274D6"))
    _draw_four_star(p, 786, 452, 76.0, s2_grad, stroke=QtGui.QColor("#523C84"), stroke_w=9.0, inner_ratio=0.28)

    # Center-top delicate white-gold sparkle star
    s3_grad = QtGui.QRadialGradient(512, 410, 62)
    s3_grad.setColorAt(0.0, QtGui.QColor("#FFFFFF"))
    s3_grad.setColorAt(0.5, QtGui.QColor("#FFF0C2"))
    s3_grad.setColorAt(1.0, QtGui.QColor("#D9AB52"))
    _draw_four_star(p, 512, 410, 58.0, s3_grad, stroke=QtGui.QColor("#6E4F26"), stroke_w=8.0, inner_ratio=0.27)

    # Accent micro star (bottom-right)
    _draw_four_star(p, 646, 636, 46.0, QtGui.QColor("#FFF3CA"), stroke=QtGui.QColor("#6E4F26"), stroke_w=6.0, inner_ratio=0.26)

    p.end()
    pil = _qimage_to_pil(img)
    pil = _add_soft_glow(pil, radius=24.0, color=(244, 212, 138, 120))
    return pil.resize((OUT_PX, OUT_PX), Image.Resampling.LANCZOS)


def render_floating_grimoire() -> Image.Image:
    """Render Star 4: Hovering open starlight travel grimoire with gilded clasps & glowing rune star."""
    img = _new_qimage()
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    ink = QtGui.QColor("#36264E")
    gold_ink = QtGui.QColor("#593E1E")

    # 1. Soft lavender-gold magic aura circle behind the hovering book
    aura = QtGui.QRadialGradient(512, 470, 350)
    aura.setColorAt(0.0, QtGui.QColor(235, 206, 255, 76))
    aura.setColorAt(0.45, QtGui.QColor(244, 212, 136, 32))
    aura.setColorAt(0.80, QtGui.QColor(244, 212, 136, 8))
    aura.setColorAt(1.0, QtGui.QColor(244, 212, 136, 0))
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(aura)
    p.drawEllipse(QtCore.QPointF(512, 470), 350, 320)

    # 2. Dangling dusty-rose & gold satin bookmark ribbon below spine
    ribbon = QtGui.QPainterPath()
    ribbon.moveTo(494, 650)
    ribbon.cubicTo(482, 745, 456, 800, 444, 868)
    ribbon.lineTo(492, 836)
    ribbon.lineTo(526, 882)
    ribbon.cubicTo(532, 808, 536, 738, 530, 650)
    ribbon.closeSubpath()
    rib_g = QtGui.QLinearGradient(460, 650, 520, 880)
    rib_g.setColorAt(0.0, QtGui.QColor("#D86C96"))
    rib_g.setColorAt(1.0, QtGui.QColor("#F3A8C4"))
    p.setPen(QtGui.QPen(ink, 12, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(rib_g)
    p.drawPath(ribbon)

    # 3. Deep starlight-plum leather hardcovers (angled open V-shape)
    cover_g = QtGui.QLinearGradient(150, 430, 870, 740)
    cover_g.setColorAt(0.0, QtGui.QColor("#5C468E"))
    cover_g.setColorAt(0.5, QtGui.QColor("#3A2A61"))
    cover_g.setColorAt(1.0, QtGui.QColor("#291C47"))

    covers = QtGui.QPainterPath()
    covers.moveTo(156, 545)
    covers.lineTo(258, 396)
    covers.quadTo(400, 442, 512, 512)
    covers.quadTo(624, 442, 766, 396)
    covers.lineTo(868, 545)
    covers.quadTo(698, 635, 512, 725)
    covers.quadTo(326, 635, 156, 545)
    covers.closeSubpath()
    p.setPen(QtGui.QPen(ink, 16, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(cover_g)
    p.drawPath(covers)

    # Antique-gold corner brackets & lower trim along covers
    gold_trim = QtGui.QLinearGradient(160, 520, 864, 710)
    gold_trim.setColorAt(0.0, QtGui.QColor("#FCE39C"))
    gold_trim.setColorAt(0.5, QtGui.QColor("#D9A84A"))
    gold_trim.setColorAt(1.0, QtGui.QColor("#F6D682"))
    p.setPen(QtGui.QPen(QtGui.QBrush(gold_trim), 14, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    trim_path = QtGui.QPainterPath()
    trim_path.moveTo(182, 548)
    trim_path.quadTo(340, 626, 512, 706)
    trim_path.quadTo(684, 626, 842, 548)
    p.drawPath(trim_path)

    # 4. Thick stacked ivory parchment page block underneath
    block = QtGui.QPainterPath()
    block.moveTo(192, 520)
    block.quadTo(352, 586, 512, 668)
    block.quadTo(672, 586, 832, 520)
    block.lineTo(816, 486)
    block.quadTo(664, 546, 512, 620)
    block.quadTo(360, 546, 208, 486)
    block.closeSubpath()
    p.setPen(QtGui.QPen(gold_ink, 11))
    p.setBrush(QtGui.QColor("#E3D2B6"))
    p.drawPath(block)

    # 5. Open softly curved warm-cream top pages (Left & Right)
    left_page = QtGui.QPainterPath()
    left_page.moveTo(512, 622)
    left_page.cubicTo(420, 528, 304, 496, 198, 492)
    left_page.lineTo(278, 344)
    left_page.cubicTo(372, 356, 456, 404, 512, 484)
    left_page.closeSubpath()

    right_page = QtGui.QPainterPath()
    right_page.moveTo(512, 622)
    right_page.cubicTo(604, 528, 720, 496, 826, 492)
    right_page.lineTo(746, 344)
    right_page.cubicTo(652, 356, 568, 404, 512, 484)
    right_page.closeSubpath()

    lp_grad = QtGui.QLinearGradient(210, 350, 512, 610)
    lp_grad.setColorAt(0.0, QtGui.QColor("#FFFDF7"))
    lp_grad.setColorAt(0.72, QtGui.QColor("#F8EFE0"))
    lp_grad.setColorAt(1.0, QtGui.QColor("#DFCBB4"))

    rp_grad = QtGui.QLinearGradient(810, 350, 512, 610)
    rp_grad.setColorAt(0.0, QtGui.QColor("#FFFDF8"))
    rp_grad.setColorAt(0.72, QtGui.QColor("#F9F1E4"))
    rp_grad.setColorAt(1.0, QtGui.QColor("#DFCBB4"))

    p.setPen(QtGui.QPen(ink, 13, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(lp_grad)
    p.drawPath(left_page)
    p.setBrush(rp_grad)
    p.drawPath(right_page)

    # 6. Delicate lilac-gold handwritten rune lines & small magic circle on pages
    p.setPen(QtGui.QPen(QtGui.QColor(136, 108, 186, 175), 9, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
    # Left page lines
    for i, (x1, y1, x2, y2) in enumerate((
        (308, 402, 434, 456),
        (286, 438, 424, 496),
        (264, 474, 386, 524),
    )):
        p.drawLine(QtCore.QPointF(x1, y1), QtCore.QPointF(x2, y2))

    # Right page star sigil + lines
    p.setPen(QtGui.QPen(QtGui.QColor(198, 148, 66, 195), 8))
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.drawEllipse(QtCore.QPointF(654, 442), 38, 32)
    _draw_four_star(p, 654, 442, 24.0, QtGui.QColor("#DFB256"), inner_ratio=0.30)
    p.setPen(QtGui.QPen(QtGui.QColor(136, 108, 186, 170), 9, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
    p.drawLine(QtCore.QPointF(584, 504), QtCore.QPointF(718, 482))

    # Center golden spine clasp dot
    p.setPen(QtGui.QPen(ink, 10))
    p.setBrush(QtGui.QColor("#F7DC91"))
    p.drawEllipse(QtCore.QPointF(512, 662), 20, 20)

    # 7. Floating luminous four-point star & micro sparkles rising above the open pages
    hero_star = QtGui.QRadialGradient(512, 258, 95)
    hero_star.setColorAt(0.0, QtGui.QColor("#FFFFFF"))
    hero_star.setColorAt(0.38, QtGui.QColor("#FCE29B"))
    hero_star.setColorAt(0.85, QtGui.QColor("#D8A646"))
    hero_star.setColorAt(1.0, QtGui.QColor("#B6822A"))
    _draw_four_star(p, 512, 258, 92.0, hero_star, stroke=gold_ink, stroke_w=10.0, inner_ratio=0.28)

    _draw_four_star(p, 386, 218, 42.0, QtGui.QColor("#DFC8FF"), stroke=QtGui.QColor("#523C84"), stroke_w=7.0, inner_ratio=0.27)
    _draw_four_star(p, 646, 232, 38.0, QtGui.QColor("#FFF3C9"), stroke=gold_ink, stroke_w=6.0, inner_ratio=0.27)

    # Tiny rising stardust dots
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    for dx, dy, dr, col in (
        (456, 336, 10, "#FFF3C6"),
        (566, 326, 9, "#DFC8FF"),
        (512, 146, 8, "#FFF8DF"),
    ):
        p.setBrush(QtGui.QColor(col))
        p.drawEllipse(QtCore.QPointF(dx, dy), dr, dr)

    p.end()
    pil = _qimage_to_pil(img)
    pil = _add_soft_shadow(pil, offset=(0, 22), radius=22.0, color=(32, 20, 54, 115))
    return pil.resize((OUT_PX, OUT_PX), Image.Resampling.LANCZOS)


def render_crescent_wand() -> Image.Image:
    """Render Star x10 milestone: Gilded crescent-moon mini witch wand with lavender orb & ribbon."""
    img = _new_qimage()
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    ink = QtGui.QColor("#483326")

    # 1. Slender tapered wooden-plum & gold wand shaft
    shaft = QtGui.QPainterPath()
    shaft.moveTo(492, 465)
    shaft.lineTo(532, 465)
    shaft.lineTo(520, 896)
    shaft.quadTo(512, 922, 504, 896)
    shaft.closeSubpath()
    sh_g = QtGui.QLinearGradient(490, 465, 535, 900)
    sh_g.setColorAt(0.0, QtGui.QColor("#7855A8"))
    sh_g.setColorAt(0.55, QtGui.QColor("#4A3472"))
    sh_g.setColorAt(1.0, QtGui.QColor("#312150"))
    p.setPen(QtGui.QPen(ink, 14, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(sh_g)
    p.drawPath(shaft)

    # Gold pommel finial at bottom + collar ring below crescent
    gold_g = QtGui.QLinearGradient(340, 150, 680, 560)
    gold_g.setColorAt(0.0, QtGui.QColor("#FFF6D2"))
    gold_g.setColorAt(0.42, QtGui.QColor("#EFC86F"))
    gold_g.setColorAt(0.85, QtGui.QColor("#C69138"))
    gold_g.setColorAt(1.0, QtGui.QColor("#F4D688"))
    p.setBrush(gold_g)
    p.drawEllipse(QtCore.QPointF(512, 904), 24, 24)
    p.drawRoundedRect(QtCore.QRectF(476, 444, 72, 42), 18, 18)

    # 2. Cute lilac-rose ribbon bow tied under the crescent collar
    bow_g = QtGui.QLinearGradient(380, 460, 640, 560)
    bow_g.setColorAt(0.0, QtGui.QColor("#F7C2D8"))
    bow_g.setColorAt(0.5, QtGui.QColor("#DC88B4"))
    bow_g.setColorAt(1.0, QtGui.QColor("#A866C6"))
    p.setBrush(bow_g)
    for sign in (-1, 1):
        loop = QtGui.QPainterPath()
        loop.moveTo(512, 500)
        loop.cubicTo(512 + sign * 75, 456, 512 + sign * 124, 492, 512 + sign * 96, 540)
        loop.cubicTo(512 + sign * 64, 564, 512 + sign * 24, 530, 512, 512)
        loop.closeSubpath()
        p.drawPath(loop)
        tail = QtGui.QPainterPath()
        tail.moveTo(512 + sign * 10, 515)
        tail.quadTo(512 + sign * 60, 565, 512 + sign * 68, 632)
        tail.lineTo(512 + sign * 36, 616)
        tail.quadTo(512 + sign * 24, 568, 512, 522)
        tail.closeSubpath()
        p.drawPath(tail)
    p.drawEllipse(QtCore.QPointF(512, 506), 22, 18)

    # 3. Sculpted gilded crescent moon head
    outer_circle = QtGui.QPainterPath()
    outer_circle.addEllipse(QtCore.QPointF(508, 286), 178, 178)
    inner_cut = QtGui.QPainterPath()
    inner_cut.addEllipse(QtCore.QPointF(566, 250), 146, 146)
    crescent = outer_circle.subtracted(inner_cut)
    p.setPen(QtGui.QPen(ink, 16, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(gold_g)
    p.drawPath(crescent)

    # 4. Luminous lavender crystal orb cradled inside the crescent + hanging star
    orb_cx, orb_cy = 554.0, 272.0
    orb_g = QtGui.QRadialGradient(orb_cx - 22, orb_cy - 24, 78)
    orb_g.setColorAt(0.0, QtGui.QColor("#FFFFFF"))
    orb_g.setColorAt(0.32, QtGui.QColor("#DFC8FF"))
    orb_g.setColorAt(0.75, QtGui.QColor("#9272DA"))
    orb_g.setColorAt(1.0, QtGui.QColor("#5C419E"))
    p.setPen(QtGui.QPen(QtGui.QColor("#4C3584"), 11))
    p.setBrush(orb_g)
    p.drawEllipse(QtCore.QPointF(orb_cx, orb_cy), 62, 62)

    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(QtGui.QColor(255, 255, 255, 230))
    p.drawEllipse(QtCore.QPointF(orb_cx - 20, orb_cy - 22), 14, 10)

    _draw_four_star(p, 658, 172, 54.0, QtGui.QColor("#FFF4CA"), stroke=ink, stroke_w=8.0, inner_ratio=0.26)
    _draw_four_star(p, 338, 198, 34.0, QtGui.QColor("#DFC8FF"), inner_ratio=0.25)

    p.end()
    pil = _qimage_to_pil(img)
    pil = _add_soft_shadow(pil, offset=(0, 18), radius=18.0, color=(36, 22, 58, 115))
    return pil.resize((OUT_PX, OUT_PX), Image.Resampling.LANCZOS)


def render_starlight_butterfly() -> Image.Image:
    """Render Star x20 milestone: Ethereal gilded-lavender stained-glass starlight butterfly."""
    img = _new_qimage()
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    ink = QtGui.QColor("#4B365E")

    # Gentle tilt so butterfly looks like it just fluttered down beside her ear
    p.save()
    p.translate(512, 512)
    p.rotate(-14.0)
    p.translate(-512, -512)

    # Upper & lower wings (slightly foreshortened left wing for graceful 3/4 flutter perspective)
    wing_specs = [
        (-1.0, 0.86),
        (1.0, 1.00),
    ]
    for sign, sx in wing_specs:
        # Upper wing
        uw = QtGui.QPainterPath()
        uw.moveTo(512, 470)
        uw.cubicTo(
            512 + sign * 115 * sx, 220,
            512 + sign * 390 * sx, 210,
            512 + sign * 356 * sx, 430,
        )
        uw.cubicTo(
            512 + sign * 330 * sx, 540,
            512 + sign * 170 * sx, 550,
            512, 515,
        )
        uw.closeSubpath()

        # Lower wing
        lw = QtGui.QPainterPath()
        lw.moveTo(512, 516)
        lw.cubicTo(
            512 + sign * 240 * sx, 515,
            512 + sign * 290 * sx, 725,
            512 + sign * 155 * sx, 775,
        )
        lw.cubicTo(
            512 + sign * 58 * sx, 808,
            512 + sign * 20 * sx, 675,
            512, 565,
        )
        lw.closeSubpath()

        wg = QtGui.QLinearGradient(512, 260, 512 + sign * 340 * sx, 760)
        wg.setColorAt(0.0, QtGui.QColor(255, 244, 206, 236))
        wg.setColorAt(0.45, QtGui.QColor(220, 194, 255, 224))
        wg.setColorAt(0.85, QtGui.QColor(156, 126, 224, 224))
        wg.setColorAt(1.0, QtGui.QColor(246, 212, 134, 236))

        p.setPen(QtGui.QPen(ink, 14, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
        p.setBrush(wg)
        p.drawPath(lw)
        p.drawPath(uw)

        # Delicate champagne-gold inner stained-glass vein arcs & star dots
        p.setPen(QtGui.QPen(QtGui.QColor("#FCE29B"), 10, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.drawArc(
            QtCore.QRectF(
                512 + (40 * sx if sign > 0 else -290 * sx),
                310,
                250 * sx,
                185,
            ),
            20 * 16,
            140 * 16,
        )
        _draw_four_star(p, 512 + sign * 225 * sx, 408, 42.0 * sx, QtGui.QColor("#FFF8DC"), inner_ratio=0.26)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor("#FFF7DC"))
        p.drawEllipse(QtCore.QPointF(512 + sign * 145 * sx, 648), 18 * sx, 18 * sx)

    # Slender velvet-gold butterfly body + curled antennae
    body_g = QtGui.QLinearGradient(490, 390, 534, 650)
    body_g.setColorAt(0.0, QtGui.QColor("#FFEFAF"))
    body_g.setColorAt(0.45, QtGui.QColor("#7D5EB8"))
    body_g.setColorAt(1.0, QtGui.QColor("#432E70"))
    p.setPen(QtGui.QPen(ink, 12))
    p.setBrush(body_g)
    p.drawRoundedRect(QtCore.QRectF(492, 435, 40, 198), 20, 20)
    p.drawEllipse(QtCore.QPointF(512, 412), 26, 26)

    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.setPen(QtGui.QPen(QtGui.QColor("#EBC26C"), 9, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
    for sign in (-1, 1):
        ant = QtGui.QPainterPath()
        ant.moveTo(512 + sign * 10, 392)
        ant.cubicTo(512 + sign * 28, 326, 512 + sign * 70, 306, 512 + sign * 88, 326)
        p.drawPath(ant)
        p.setBrush(QtGui.QColor("#FFF4CB"))
        p.drawEllipse(QtCore.QPointF(512 + sign * 88, 326), 10, 10)
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)

    p.restore()
    _draw_four_star(p, 266, 224, 42.0, QtGui.QColor("#FFF5CF"), inner_ratio=0.24)
    _draw_four_star(p, 792, 718, 34.0, QtGui.QColor("#DFC8FF"), inner_ratio=0.25)

    p.end()
    pil = _qimage_to_pil(img)
    pil = _add_soft_glow(pil, radius=20.0, color=(240, 212, 146, 110))
    return pil.resize((OUT_PX, OUT_PX), Image.Resampling.LANCZOS)


def render_celestial_sigil() -> Image.Image:
    """Render Star x30 milestone: Airy royal astrolabe magic circle worn behind the doll (layer='back')."""
    img = _new_qimage()
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    cx, cy = 512.0, 512.0

    # Soft translucent twilight-gold radial wash behind rings
    bg = QtGui.QRadialGradient(cx, cy, 460)
    bg.setColorAt(0.0, QtGui.QColor(218, 194, 255, 58))
    bg.setColorAt(0.65, QtGui.QColor(244, 212, 138, 42))
    bg.setColorAt(1.0, QtGui.QColor(244, 212, 138, 0))
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawEllipse(QtCore.QPointF(cx, cy), 460, 460)

    # Outer double astrolabe rings
    ring_g = QtGui.QLinearGradient(80, 80, 944, 944)
    ring_g.setColorAt(0.0, QtGui.QColor(255, 244, 206, 225))
    ring_g.setColorAt(0.5, QtGui.QColor(216, 190, 252, 220))
    ring_g.setColorAt(1.0, QtGui.QColor(242, 204, 118, 225))

    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.setPen(QtGui.QPen(QtGui.QBrush(ring_g), 14))
    p.drawEllipse(QtCore.QPointF(cx, cy), 420, 420)
    p.setPen(QtGui.QPen(QtGui.QColor(238, 206, 132, 185), 7, QtCore.Qt.PenStyle.DashLine))
    p.drawEllipse(QtCore.QPointF(cx, cy), 384, 384)
    p.setPen(QtGui.QPen(QtGui.QColor(208, 184, 248, 175), 9))
    p.drawEllipse(QtCore.QPointF(cx, cy), 312, 312)

    # 8-pointed star geometry connecting the inner & outer rings
    for offset in (0.0, math.pi / 4.0):
        pts = [
            QtCore.QPointF(cx + math.cos(offset + i * math.pi / 2.0) * 384, cy + math.sin(offset + i * math.pi / 2.0) * 384)
            for i in range(4)
        ]
        p.setPen(QtGui.QPen(QtGui.QColor(244, 214, 142, 145), 7))
        p.drawPolygon(QtGui.QPolygonF(pts))

    # 12 zodiac tick beads & 8 cardinal stars around outer ring
    for i in range(12):
        ang = i * (2.0 * math.pi / 12.0) - math.pi / 2.0
        px = cx + math.cos(ang) * 420
        py = cy + math.sin(ang) * 420
        if i % 3 == 0:
            _draw_four_star(p, px, py, 54.0, QtGui.QColor("#FFF4CC"), stroke=QtGui.QColor("#785828"), stroke_w=7.0, inner_ratio=0.27)
        else:
            p.setPen(QtGui.QPen(QtGui.QColor("#6E5496"), 5))
            p.setBrush(QtGui.QColor("#E8D6FF" if i % 2 else "#FCE29E"))
            p.drawEllipse(QtCore.QPointF(px, py), 15, 15)

    p.end()
    pil = _qimage_to_pil(img)
    pil = _add_soft_glow(pil, radius=18.0, color=(238, 208, 140, 100))
    return pil.resize((OUT_PX, OUT_PX), Image.Resampling.LANCZOS)


def render_star_lantern() -> Image.Image:
    """Render Star x40 milestone: Cozy hovering antique-gold & starry-glass wish lantern."""
    img = _new_qimage()
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    ink = QtGui.QColor("#483322")

    # Warm comforting amber-gold halo around glass chamber
    glow = QtGui.QRadialGradient(512, 540, 310)
    glow.setColorAt(0.0, QtGui.QColor(255, 232, 152, 130))
    glow.setColorAt(0.55, QtGui.QColor(244, 204, 120, 42))
    glow.setColorAt(1.0, QtGui.QColor(244, 204, 120, 0))
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(QtCore.QPointF(512, 540), 310, 310)

    gold_g = QtGui.QLinearGradient(290, 180, 730, 840)
    gold_g.setColorAt(0.0, QtGui.QColor("#FFF6D2"))
    gold_g.setColorAt(0.45, QtGui.QColor("#EBC368"))
    gold_g.setColorAt(0.85, QtGui.QColor("#BA8632"))
    gold_g.setColorAt(1.0, QtGui.QColor("#F4D688"))

    # Top hanging ring & curved wire handle
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.setPen(QtGui.QPen(ink, 24, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
    p.drawEllipse(QtCore.QPointF(512, 156), 54, 54)
    p.setPen(QtGui.QPen(QtGui.QBrush(gold_g), 13))
    p.drawEllipse(QtCore.QPointF(512, 156), 54, 54)

    # Frosted starry glass lantern body
    glass = QtGui.QPainterPath()
    glass.moveTo(356, 360)
    glass.cubicTo(314, 480, 326, 650, 386, 738)
    glass.lineTo(638, 738)
    glass.cubicTo(698, 650, 710, 480, 668, 360)
    glass.closeSubpath()

    gl_g = QtGui.QRadialGradient(512, 545, 220)
    gl_g.setColorAt(0.0, QtGui.QColor("#FFFDF2"))
    gl_g.setColorAt(0.42, QtGui.QColor("#FFEBA8"))
    gl_g.setColorAt(0.82, QtGui.QColor("#DCC2F8"))
    gl_g.setColorAt(1.0, QtGui.QColor("#8C6EC4"))
    p.setPen(QtGui.QPen(ink, 15))
    p.setBrush(gl_g)
    p.drawPath(glass)

    # Floating bright wish star suspended inside the glass
    _draw_four_star(p, 512, 546, 110.0, QtGui.QColor("#FFFFFF"), stroke=QtGui.QColor("#D99E34"), stroke_w=10.0, inner_ratio=0.30)
    _draw_four_star(p, 424, 466, 30.0, QtGui.QColor("#FFF9DE"), inner_ratio=0.25)
    _draw_four_star(p, 602, 624, 28.0, QtGui.QColor("#FFF9DE"), inner_ratio=0.25)

    # Ornate curved gold cage ribs across glass
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    for ox in (-78, 78):
        rib = QtGui.QPainterPath()
        rib.moveTo(512 + ox * 0.8, 362)
        rib.cubicTo(512 + ox * 1.45, 490, 512 + ox * 1.35, 640, 512 + ox * 0.72, 738)
        p.setPen(QtGui.QPen(ink, 16))
        p.drawPath(rib)
        p.setPen(QtGui.QPen(QtGui.QBrush(gold_g), 9))
        p.drawPath(rib)

    # Lantern dome cap & scalloped base + dangling tassel
    cap = QtGui.QPainterPath()
    cap.moveTo(318, 366)
    cap.cubicTo(356, 250, 444, 214, 512, 214)
    cap.cubicTo(580, 214, 668, 250, 706, 366)
    cap.closeSubpath()
    p.setPen(QtGui.QPen(ink, 15, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(gold_g)
    p.drawPath(cap)

    # Base plinth
    base = QtGui.QPainterPath()
    base.addRoundedRect(QtCore.QRectF(352, 728, 320, 62), 26, 26)
    p.drawPath(base)

    # Cute lavender silk tassel beneath base
    tassel = QtGui.QPainterPath()
    tassel.moveTo(494, 796)
    tassel.lineTo(530, 796)
    tassel.lineTo(548, 906)
    tassel.quadTo(512, 926, 476, 906)
    tassel.closeSubpath()
    tas_g = QtGui.QLinearGradient(490, 796, 535, 920)
    tas_g.setColorAt(0.0, QtGui.QColor("#C8B0FA"))
    tas_g.setColorAt(1.0, QtGui.QColor("#7A5CC0"))
    p.setBrush(tas_g)
    p.drawPath(tassel)
    p.setBrush(gold_g)
    p.drawEllipse(QtCore.QPointF(512, 804), 22, 16)

    p.end()
    pil = _qimage_to_pil(img)
    pil = _add_soft_shadow(pil, offset=(0, 18), radius=18.0, color=(36, 22, 54, 110))
    return pil.resize((OUT_PX, OUT_PX), Image.Resampling.LANCZOS)


def main() -> int:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    generators = {
        "star-hairpin.png": render_star_hairpin,
        "mini-crown.png": render_mini_crown,
        "stardust-halo.png": render_stardust_halo,
        "floating-grimoire.png": render_floating_grimoire,
        "crescent-wand.png": render_crescent_wand,
        "starlight-butterfly.png": render_starlight_butterfly,
        "celestial-sigil.png": render_celestial_sigil,
        "star-lantern.png": render_star_lantern,
    }
    for fname, fn in generators.items():
        out_path = OUT_DIR / fname
        sprite = fn()
        sprite.save(out_path, format="PNG", optimize=True)
        print(f"generated {out_path.name}: {sprite.size}, {out_path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
