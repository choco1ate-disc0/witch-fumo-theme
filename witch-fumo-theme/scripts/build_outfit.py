#!/usr/bin/env python3
"""Reusable asset pipeline for witch-fumo-theme.

Pipeline stages per outfit variant:
  1. Border-seeded chroma/backdrop matting + boundary despill -> crisp RGBA doll cutout
     with unified 3:4 -> 1:1 camera framing so hat_on and hat_off stay pixel-locked.
  2. Foreground-bbox pre-alignment + subpixel ECC alignment (cv2.findTransformECC)
     of 2x2 four-stage blink sheet & expression patches back onto the high-res master.
  3. Single-step LANCZOS4 elastic remap (breathing heave, gentle sway, tail wag,
     ear twitch, happy bounce, bristled eyeroll shake, and four-point sparkles).
  4. 36-frame closed-loop variable-framerate animated WebP export (quality=93,
     minimize_size=True, strict <= 4 MiB guard) for both Smooth and Stopmotion presets.
  5. 2K Home (2560x1600, vertical 7%-39% on pillow ledge, bottom fade to #FAF6F2)
     and Chat (2400x1800, bottom-right safe zone) layered composition with bit-exact
     static regions outside the animated box for minimal WebP delta size.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw

MAX_WEBP_BYTES = 4 * 1024 * 1024
FELT_MILK_RGB = np.array([250, 246, 242], dtype=np.uint8)  # #FAF6F2

# 36-frame closed-loop variable-framerate timeline:
# Normal frames: 68ms, blink transitions: 40ms, full-closed hold: 120ms.
# Blink stages: 0=open, 1=35% light close, 2=75% crescent, 3=100% closed lashes.
SMOOTH_SPEC: list[tuple[int, int]] = [
    (0, 68), (0, 68), (0, 68), (0, 68), (0, 68), (0, 68),
    (0, 68), (0, 68), (0, 68), (0, 68), (0, 68), (0, 68),
    (0, 68), (0, 68), (0, 68), (0, 68), (0, 68), (0, 68),
    (0, 68), (0, 68), (0, 68), (0, 68), (0, 68), (0, 68),
    (1, 40), (2, 40), (3, 120), (2, 40), (1, 40),
    (0, 68), (0, 68), (0, 68), (0, 68), (0, 68), (0, 68), (0, 68),
]
assert len(SMOOTH_SPEC) == 36

# Low-framerate tactile stop-motion preset (12 frames, same closed-loop feel).
STOPMOTION_SPEC: list[tuple[int, int]] = [
    (0, 210), (0, 210), (0, 210), (0, 210),
    (0, 210), (0, 210), (0, 210), (0, 210),
    (1, 65), (3, 140), (1, 65), (0, 210),
]


def load_rgba(path: Path, frame_idx: int = 0) -> np.ndarray:
    with Image.open(path) as im:
        if frame_idx > 0 and getattr(im, "n_frames", 1) > frame_idx:
            im.seek(frame_idx)
        return np.array(im.convert("RGBA"), dtype=np.uint8)


def normalize_master_to_reference(
    master_rgba: np.ndarray,
    ref_rgba: np.ndarray,
    target_size: int = 820,
    is_hat_on: bool = False,
) -> np.ndarray:
    """Scale and anchor a new Fumo master cutout onto the exact reference doll framing."""
    ref_sq = place_in_unified_square(ref_rgba, target_size=target_size)
    rx0, ry0, rx1, ry1 = foreground_bbox(ref_sq)
    rw, rh = max(1, rx1 - rx0), max(1, ry1 - ry0)
    rcx = int(round((rx0 + rx1) * 0.5))

    mx0, my0, mx1, my1 = foreground_bbox(master_rgba)
    mw, mh = max(1, mx1 - mx0), max(1, my1 - my0)
    crop = master_rgba[my0:my1, mx0:mx1]

    if is_hat_on:
        # For hooded/hatted variants, match body width/lower silhouette rather than total height so hood rises naturally.
        s = min(rw / float(mw), (rh * 1.12) / float(mh))
    else:
        s = rh / float(mh)

    nw = max(1, int(round(mw * s)))
    nh = max(1, int(round(mh * s)))
    scaled = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_LANCZOS4)

    canvas = np.zeros((target_size, target_size, 4), dtype=np.uint8)
    tx0 = rcx - nw // 2
    ty0 = ry1 - nh
    sx0, sy0 = max(0, -tx0), max(0, -ty0)
    ex0, ey0 = max(0, tx0), max(0, ty0)
    cw = min(nw - sx0, target_size - ex0)
    ch = min(nh - sy0, target_size - ey0)
    if cw > 0 and ch > 0:
        canvas[ey0:ey0 + ch, ex0:ex0 + cw] = scaled[sy0:sy0 + ch, sx0:sx0 + cw]
    return canvas


def detect_backdrop_mode(rgba: np.ndarray) -> str:
    h, w = rgba.shape[:2]
    border = np.concatenate([
        rgba[0, :, :3], rgba[h - 1, :, :3], rgba[:, 0, :3], rgba[:, w - 1, :3]
    ], axis=0)
    med = np.median(border, axis=0)
    r, g, b = float(med[0]), float(med[1]), float(med[2])
    if g > r + 28 and g > b + 28:
        return "green"
    if r > 235 and g > 235 and b > 235:
        return "white"
    return "auto"


def extract_foreground_rgba(rgba: np.ndarray, bg_key: str = "auto") -> np.ndarray:
    """Extract clean foreground RGBA cutout using border-seeded chroma matte + boundary despill."""
    out = rgba.copy()
    if np.mean(out[:, :, 3] < 245) > 0.08:
        return out

    mode = detect_backdrop_mode(out) if bg_key == "auto" else bg_key
    rgb = out[:, :, :3]
    h, w = rgb.shape[:2]

    border = np.concatenate([
        rgb[0, :], rgb[h - 1, :], rgb[:, 0], rgb[:, w - 1]
    ], axis=0).astype(np.float32)
    bg_rgb = np.median(border, axis=0)

    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    bg_lab = cv2.cvtColor(np.uint8([[bg_rgb]]), cv2.COLOR_RGB2LAB).astype(np.float32)[0, 0]
    dist_lab = np.linalg.norm(lab - bg_lab[None, None, :], axis=2)

    if mode == "green":
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        r_f = rgb[:, :, 0].astype(np.float32)
        g_f = rgb[:, :, 1].astype(np.float32)
        b_f = rgb[:, :, 2].astype(np.float32)
        green_excess = g_f - np.maximum(r_f, b_f)
        green_hue = (hsv[:, :, 0] >= 35) & (hsv[:, :, 0] <= 95) & (hsv[:, :, 1] >= 42)
        bg_candidate = (dist_lab < 30.0) | (green_hue & (green_excess > 24.0))
        soft_lo, soft_hi = 16.0, 44.0
    elif mode == "white":
        dist_rgb = np.linalg.norm(rgb.astype(np.float32) - bg_rgb[None, None, :], axis=2)
        bg_candidate = (dist_lab < 11.5) & (dist_rgb < 22.0)
        soft_lo, soft_hi = 6.0, 18.0
    else:
        bg_candidate = dist_lab < 18.0
        soft_lo, soft_hi = 10.0, 26.0

    # Keep only background connected to the outer image perimeter so interior colors (like teal gems) stay intact.
    _, labels = cv2.connectedComponents(bg_candidate.astype(np.uint8), connectivity=4)
    border_labels = np.unique(np.concatenate([
        labels[0, :], labels[h - 1, :], labels[:, 0], labels[:, w - 1]
    ]))
    border_labels = border_labels[border_labels != 0]
    exterior_bg = np.isin(labels, border_labels)

    # Also detect enclosed pure chroma-green pockets (e.g. inside dangling star charm ring or narrow hair wisps).
    if mode == "green":
        r_f = rgb[:, :, 0].astype(np.float32)
        g_f = rgb[:, :, 1].astype(np.float32)
        b_f = rgb[:, :, 2].astype(np.float32)
        green_ex = g_f - np.maximum(r_f, b_f)
        lime_hue = (hsv[:, :, 0] >= 42) & (hsv[:, :, 0] <= 86) & (hsv[:, :, 1] >= 75)
        pure_green_hole = ((dist_lab < 32.0) & (green_ex > 40.0)) | (lime_hue & (green_ex > 36.0))
        exterior_bg = exterior_bg | pure_green_hole

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    ext_u8 = exterior_bg.astype(np.uint8)
    edge_band = (cv2.dilate(ext_u8, kernel, iterations=2) - cv2.erode(ext_u8, kernel, iterations=1)) > 0

    alpha = np.where(exterior_bg, 0.0, 1.0).astype(np.float32)
    soft_alpha = np.clip((dist_lab - soft_lo) / max(1e-3, (soft_hi - soft_lo)), 0.0, 1.0)
    alpha = np.where(edge_band, soft_alpha, alpha)
    alpha = cv2.GaussianBlur(alpha, (3, 3), 0.65)
    alpha = np.where(exterior_bg & (alpha < 0.22), 0.0, alpha)

    # Despill green bounce strictly along semi-transparent boundary pixels without shifting teal/cyan fabrics.
    if mode == "green":
        despill_mask = edge_band | (alpha < 0.99)
        r = out[:, :, 0].astype(np.float32)
        g = out[:, :, 1].astype(np.float32)
        b = out[:, :, 2].astype(np.float32)
        g_clamped = np.minimum(g, np.maximum(r, b) + 3.0)
        out[:, :, 1] = np.where(despill_mask, g_clamped, g).astype(np.uint8)

    out[:, :, 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    return out


def place_in_unified_square(rgba: np.ndarray, target_size: int = 860) -> np.ndarray:
    """Place portrait/square image into a unified 1:1 square canvas preserving exact normalized scale."""
    h, w = rgba.shape[:2]
    side = max(w, h)
    canvas = np.zeros((side, side, 4), dtype=np.uint8)
    ox = (side - w) // 2
    oy = (side - h) // 2
    canvas[oy:oy + h, ox:ox + w] = rgba
    if side != target_size:
        canvas = cv2.resize(canvas, (target_size, target_size), interpolation=cv2.INTER_LANCZOS4)
    return canvas


def foreground_bbox(rgba: np.ndarray, thresh: int = 32) -> tuple[int, int, int, int]:
    ys, xs = np.where(rgba[:, :, 3] > thresh)
    if len(xs) == 0 or len(ys) == 0:
        h, w = rgba.shape[:2]
        return 0, 0, w, h
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def prealign_donor_to_master(master_rgba: np.ndarray, donor_rgba: np.ndarray) -> np.ndarray:
    """Match donor foreground bbox scale/position to master before ECC when quadrant framing differs."""
    h, w = master_rgba.shape[:2]
    donor_sq = place_in_unified_square(donor_rgba, target_size=w)

    mx0, my0, mx1, my1 = foreground_bbox(master_rgba)
    dx0, dy0, dx1, dy1 = foreground_bbox(donor_sq)
    mw, mh = max(1, mx1 - mx0), max(1, my1 - my0)
    dw, dh = max(1, dx1 - dx0), max(1, dy1 - dy0)

    # If donor already matches master framing closely (< 3% scale/shift diff), keep raw unified framing.
    scale_ratio_x = mw / dw
    scale_ratio_y = mh / dh
    cx_diff = abs((mx0 + mx1) * 0.5 - (dx0 + dx1) * 0.5) / w
    cy_diff = abs((my0 + my1) * 0.5 - (dy0 + dy1) * 0.5) / h
    if abs(scale_ratio_x - 1.0) < 0.035 and abs(scale_ratio_y - 1.0) < 0.035 and cx_diff < 0.025 and cy_diff < 0.025:
        return donor_sq

    # Uniformly scale donor cutout using bottom-center anchor so body/face align cleanly onto master.
    s = 0.5 * (scale_ratio_x + scale_ratio_y)
    # Guard against cross-variant hat-on donor -> hat-off master: if donor is taller due to hat, trust unified frame!
    if donor_sq.shape == master_rgba.shape and (dy0 < my0 - h * 0.05) and abs(dy1 - my1) < h * 0.025:
        return donor_sq

    crop = donor_sq[dy0:dy1, dx0:dx1]
    nw = max(1, int(round(dw * s)))
    nh = max(1, int(round(dh * s)))
    scaled = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_LANCZOS4)

    out = np.zeros_like(master_rgba)
    mcx = int(round((mx0 + mx1) * 0.5))
    tx0 = mcx - nw // 2
    ty0 = my1 - nh
    sx0 = max(0, -tx0)
    sy0 = max(0, -ty0)
    ex0 = max(0, tx0)
    ey0 = max(0, ty0)
    cw = min(nw - sx0, w - ex0)
    ch = min(nh - sy0, h - ey0)
    if cw > 0 and ch > 0:
        out[ey0:ey0 + ch, ex0:ex0 + cw] = scaled[sy0:sy0 + ch, sx0:sx0 + cw]
    return out


def split_2x2_grid(sheet_rgba: np.ndarray, trim_px: int = 2) -> list[np.ndarray]:
    """Split a 2x2 sequence image into [top-left, top-right, bottom-left, bottom-right]."""
    h, w = sheet_rgba.shape[:2]
    mh, mw = h // 2, w // 2
    t = max(0, trim_px)
    return [
        sheet_rgba[t:mh - t, t:mw - t].copy(),
        sheet_rgba[t:mh - t, mw + t:w - t].copy(),
        sheet_rgba[mh + t:h - t, t:mw - t].copy(),
        sheet_rgba[mh + t:h - t, mw + t:w - t].copy(),
    ]


def ecc_align_patch(
    master_rgba: np.ndarray,
    donor_rgba: np.ndarray,
    roi_norm: tuple[float, float, float, float],
    feather_px: int = 12,
    use_anchor_frame: bool = True,
    skip_prealign: bool = False,
) -> np.ndarray:
    """Subpixel ECC-align donor onto master using stable surrounding face/bangs landmarks, then blend ROI."""
    h, w = master_rgba.shape[:2]
    if skip_prealign and donor_rgba.shape == master_rgba.shape:
        donor_aligned_coarse = donor_rgba.copy()
    else:
        donor_aligned_coarse = prealign_donor_to_master(master_rgba, donor_rgba)

    master_gray = cv2.cvtColor(master_rgba[:, :, :3], cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    donor_gray = cv2.cvtColor(donor_aligned_coarse[:, :, :3], cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0

    rx0, ry0, rx1, ry1 = roi_norm
    ax0 = max(0, int((rx0 - 0.11) * w))
    ay0 = max(0, int((ry0 - 0.12) * h))
    ax1 = min(w, int((rx1 + 0.11) * w))
    ay1 = min(h, int((ry1 + 0.13) * h))

    tpl = master_gray[ay0:ay1, ax0:ax1]
    inp = donor_gray[ay0:ay1, ax0:ax1]

    # Mask out the inner changing eyes/mouth during ECC so ECC locks onto static bangs, cheeks, collar & bow!
    ecc_mask = None
    if use_anchor_frame:
        ecc_mask = np.full(tpl.shape, 255, dtype=np.uint8)
        ix0 = max(0, int(rx0 * w) - ax0)
        iy0 = max(0, int(ry0 * h) - ay0)
        ix1 = min(ecc_mask.shape[1], int(rx1 * w) - ax0)
        iy1 = min(ecc_mask.shape[0], int(ry1 * h) - ay0)
        ecc_mask[iy0:iy1, ix0:ix1] = 0
        # Also ignore transparent backdrop pixels
        alpha_crop = master_rgba[ay0:ay1, ax0:ax1, 3]
        ecc_mask[alpha_crop < 200] = 0

    warp = np.eye(2, 3, dtype=np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 150, 1e-6)
    aligned_ok = False
    # For same-frame expression transfers (skip_prealign=True), use pure translation so eyes never tilt/shear.
    motion_candidates = (
        (cv2.MOTION_TRANSLATION,)
        if skip_prealign
        else (cv2.MOTION_AFFINE, cv2.MOTION_EUCLIDEAN, cv2.MOTION_TRANSLATION)
    )
    for motion in motion_candidates:
        try:
            warp_try = np.eye(2, 3, dtype=np.float32)
            cv2.findTransformECC(tpl, inp, warp_try, motion, criteria, ecc_mask, 5)
            sx = math.hypot(warp_try[0, 0], warp_try[1, 0])
            sy = math.hypot(warp_try[0, 1], warp_try[1, 1])
            if 0.88 <= sx <= 1.12 and 0.88 <= sy <= 1.12 and abs(warp_try[0, 2]) < w * 0.09 and abs(warp_try[1, 2]) < h * 0.09:
                warp = warp_try
                aligned_ok = True
                break
        except cv2.error:
            continue

    if aligned_ok:
        local_warped = cv2.warpAffine(
            donor_aligned_coarse[ay0:ay1, ax0:ax1],
            warp,
            (ax1 - ax0, ay1 - ay0),
            flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP,
            borderMode=cv2.BORDER_REPLICATE,
        )
        warped_full = master_rgba.copy()
        warped_full[ay0:ay1, ax0:ax1] = local_warped
    else:
        warped_full = donor_aligned_coarse

    # Feathered elliptical blend mask over the expression ROI
    mask = np.zeros((h, w), dtype=np.float32)
    cx = int(0.5 * (rx0 + rx1) * w)
    cy = int(0.5 * (ry0 + ry1) * h)
    rad_x = max(8, int(0.5 * (rx1 - rx0) * w))
    rad_y = max(8, int(0.5 * (ry1 - ry0) * h))
    cv2.ellipse(mask, (cx, cy), (rad_x, rad_y), 0, 0, 360, 1.0, -1)
    k = max(3, (feather_px * 2) | 1)
    mask = cv2.GaussianBlur(mask, (k, k), feather_px * 0.42)

    # Gentle skin-tone balance along mask ring to prevent any seam halo
    ring = (mask > 0.06) & (mask < 0.45) & (master_rgba[:, :, 3] > 210)
    warped_rgb = warped_full[:, :, :3].astype(np.float32)
    master_rgb = master_rgba[:, :, :3].astype(np.float32)
    if np.count_nonzero(ring) > 30:
        for ch in range(3):
            diff = float(np.median(master_rgb[:, :, ch][ring] - warped_rgb[:, :, ch][ring]))
            warped_rgb[:, :, ch] = np.clip(warped_rgb[:, :, ch] + np.clip(diff, -10.0, 10.0), 0, 255)

    blended = master_rgba.copy()
    m3 = mask[:, :, None] * (master_rgba[:, :, 3:4].astype(np.float32) / 255.0)
    blended[:, :, :3] = np.clip(master_rgb * (1.0 - m3) + warped_rgb * m3, 0, 255).astype(np.uint8)
    return blended


def compute_tail_rig(rgba: np.ndarray) -> tuple[np.ndarray, float, float] | None:
    """Build a C1-continuous, crack-free tail wag weight field (0 on body/cloak, 1 at free tail tip).

    Returns (weight_map_float32, root_x_px, root_y_px) or None if no protruding lower-left cat tail exists.
    Because this weight map is applied inside the SAME single cv2.remap as the body with exact weight=0
    along the cloak/body boundary, it is mathematically impossible for a seam crack or tear to appear.
    """
    h, w = rgba.shape[:2]
    hsv = cv2.cvtColor(rgba[:, :, :3], cv2.COLOR_RGB2HSV)
    a = rgba[:, :, 3]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn, yn = xx / float(w), yy / float(h)

    # Protruding silver-white plush/anime cat tail sits on the lower-left (supports both seated Fumo & standing Chibi)
    # Cloak/skirt boundary slopes smoothly from (0.345, 0.72) down to (0.295, 0.89)
    cloak_line_x = 0.348 - np.clip(yn - 0.700, 0.0, 0.25) * 0.24
    is_outfit_fabric = (
        ((hsv[:, :, 0] >= 115) & (hsv[:, :, 0] <= 176) & (hsv[:, :, 1] >= 34))
        | (hsv[:, :, 1] >= 46)
        | (hsv[:, :, 2] < 82)
    )
    tail_zone = (xn >= 0.12) & (xn <= cloak_line_x) & (yn >= 0.67) & (yn <= 0.92)
    tail_seed = tail_zone & (a > 24) & (~is_outfit_fabric)

    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    closed = cv2.morphologyEx(tail_seed.astype(np.uint8), cv2.MORPH_CLOSE, k_close)
    closed = (closed > 0) & (a > 12) & (~is_outfit_fabric) & (yn >= 0.66) & (xn <= cloak_line_x + 0.012)

    n_lbl, labels, stats, _ = cv2.connectedComponentsWithStats(closed.astype(np.uint8), connectivity=8)
    tail_core = None
    is_right_tail = False
    if n_lbl > 1:
        best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        if stats[best, cv2.CC_STAT_AREA] >= 300:
            tail_core = labels == best

    # Fallback: detect protruding lower-right plush dragon tail when no lower-left cat tail exists
    if tail_core is None:
        right_zone = (xn >= 0.652) & (xn <= 0.85) & (yn >= 0.745) & (yn <= 0.875)
        right_seed = right_zone & (a > 24)
        r_closed = cv2.morphologyEx(right_seed.astype(np.uint8), cv2.MORPH_CLOSE, k_close) > 0
        rn_lbl, r_labels, r_stats, _ = cv2.connectedComponentsWithStats(r_closed.astype(np.uint8), connectivity=8)
        if rn_lbl <= 1:
            return None
        r_best = 1 + int(np.argmax(r_stats[1:, cv2.CC_STAT_AREA]))
        if r_stats[r_best, cv2.CC_STAT_AREA] < 300:
            return None
        tail_core = r_labels == r_best
        is_right_tail = True

    # Locate the exact tail root (where the protruding tail tucks behind the cloak/legs)
    tys, txs = np.where(tail_core)
    if is_right_tail:
        root_x = float(np.percentile(txs, 4))
        near_root = txs <= (root_x + w * 0.035)
    else:
        root_x = float(np.percentile(txs, 96))
        near_root = txs >= (root_x - w * 0.035)
    root_y = float(np.median(tys[near_root])) if np.any(near_root) else float(np.median(tys))

    # Distance from non-tail solid body/outfit pixels: strictly 0 on every cloak/skirt/boot pixel!
    body_solid = (a > 20) & (~tail_core)
    # Dilate body_solid slightly by 4px so the seam band is locked 100% rigid with the cloak hem
    k_seam = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    body_guard = cv2.dilate(body_solid.astype(np.uint8), k_seam, iterations=1) > 0

    dist_from_body = cv2.distanceTransform((~body_guard).astype(np.uint8), cv2.DIST_L2, 5)
    ramp_px = max(32.0, w * 0.095)
    t_body = np.clip(dist_from_body / ramp_px, 0.0, 1.0)
    # Smootherstep C1 ramp: 0 at cloak boundary, smoothly rising to 1 toward tail tip
    w_body = t_body * t_body * (3.0 - 2.0 * t_body)

    # Also ramp smoothly with radial distance from the tail root pivot so the root bends organically
    dist_from_root = np.hypot(xx - root_x, yy - root_y)
    t_root = np.clip((dist_from_root - w * 0.015) / (w * 0.110), 0.0, 1.0)
    w_root = t_root * t_root * (3.0 - 2.0 * t_root)

    # Confine to tail + generous transparent exterior halo (26px) so outer fur silhouette bends without clipping
    k_halo = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (53, 53))
    tail_halo = cv2.dilate(tail_core.astype(np.uint8), k_halo, iterations=1).astype(np.float32)
    tail_halo = cv2.GaussianBlur(tail_halo, (21, 21), 6.0)

    weight = (w_body * w_root * tail_halo).astype(np.float32)
    weight = cv2.GaussianBlur(weight, (25, 25), 7.5)
    # Re-clamp exact zero on protected solid body pixels (feathering smoothly outside body_solid)
    weight[body_solid] = 0.0
    return weight, root_x, root_y


def extract_tail_and_body_layers(rgba: np.ndarray) -> tuple[np.ndarray, float, float] | None:
    """Backward-compatible wrapper returning continuous crack-free tail rig (weight_map, root_x, root_y)."""
    return compute_tail_rig(rgba)


def elastic_warp_frame(
    rgba: np.ndarray,
    phase: float,
    preset: str = "idle",
    tail_anchor: tuple[float, float] = (0.24, 0.81),
    ear_anchors: tuple[tuple[float, float], tuple[float, float]] = ((0.35, 0.28), (0.65, 0.28)),
    layers: tuple[np.ndarray, float, float] | None = None,
) -> np.ndarray:
    """Apply single-step LANCZOS4 continuous elastic deformation (zero-crack tail wag, hat-safe reactions)."""
    h, w = rgba.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = xx / float(w)
    yn = yy / float(h)

    pivot_y = 0.89
    rel_y = np.clip(pivot_y - yn, 0.0, 1.0)
    rel_x = xn - 0.50

    s1 = math.sin(phase)
    s2 = math.sin(2.0 * phase)

    breath_amp = 0.0068
    sway_amp = 0.0062
    tail_deg = 6.0 * s2
    hop_y = 0.0
    head_shake = 0.0

    if preset == "smug":
        breath_amp = 0.0085
        sway_amp = 0.0095
        tail_deg = 8.0 * s2
    elif preset == "pout":
        # Clean sulky puff-and-sway with ZERO local ear Gaussian warp so hats, hoods & headbands never distort
        breath_amp = 0.0095
        sway_amp = 0.0082
        tail_deg = 7.8 * math.sin(3.0 * phase)
    elif preset == "shy":
        breath_amp = 0.0078
        sway_amp = 0.0088
        tail_deg = 10.5 * math.sin(2.0 * phase)
    elif preset == "happy":
        breath_amp = 0.0095
        hop_y = -0.020 * max(0.0, math.sin(2.0 * phase))
        sway_amp = 0.0075
        tail_deg = 9.5 * s2
    elif preset == "entrance":
        breath_amp = 0.0095
        hop_y = -0.024 * max(0.0, math.sin(phase))
        sway_amp = 0.010
        tail_deg = 11.0 * s2
    elif preset == "eyeroll":
        breath_amp = 0.0045
        sway_amp = 0.0038
        head_shake = 0.006 * math.sin(5.0 * phase) * math.exp(-0.5 * ((phase / (2.0 * math.pi)) - 0.45) ** 2 / 0.09)
        tail_deg = 11.0 * math.sin(6.0 * phase)

    # Base continuous body displacement (breathing, gentle sway, reaction hop)
    dx_px = -(sway_amp * s1 + head_shake) * (rel_y ** 1.25) * w
    dy_px = (-(breath_amp * s1) * (rel_y ** 0.95) - hop_y * np.clip(1.12 - yn * 0.22, 0.25, 1.0)) * h
    if preset == "happy":
        squash = 0.014 * math.sin(2.0 * phase)
        dx_px -= squash * rel_x * np.clip(rel_y * 1.4, 0.0, 1.0) * w

    # Blend C1-continuous tail tip rotation directly into the SAME remap (exact 0 at cloak seam -> zero cracks!)
    if layers is not None and abs(tail_deg) > 1e-4:
        tail_weight, root_x, root_y = layers
        ang = math.radians(tail_deg) * tail_weight
        ca = np.cos(-ang)
        sa = np.sin(-ang)
        rx = xx - root_x
        ry = yy - root_y
        rot_dx = (rx * ca - ry * sa) - rx
        rot_dy = (rx * sa + ry * ca) - ry
        dx_px = dx_px + rot_dx
        dy_px = dy_px + rot_dy

    map_x = (xx + dx_px).astype(np.float32)
    map_y = (yy + dy_px).astype(np.float32)
    return cv2.remap(
        rgba, map_x, map_y,
        interpolation=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )


def draw_sparkles(rgba: np.ndarray, phase: float, accent: str = "idle") -> np.ndarray:
    """Overlay delicate animated four-pointed embroidered sparkles onto RGBA canvas."""
    im = Image.fromarray(rgba, mode="RGBA")
    overlay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = im.size

    if accent == "eyeroll":
        stars = [
            (0.83, 0.22, 0.020, 0.0, (152, 126, 200)),
            (0.16, 0.28, 0.015, 2.0, (186, 146, 198)),
        ]
    elif accent == "shy":
        stars = [
            (0.15, 0.25, 0.021, 0.4, (238, 166, 196)),
            (0.85, 0.24, 0.022, 2.2, (236, 174, 202)),
            (0.87, 0.42, 0.015, 4.1, (224, 190, 124)),
        ]
    elif accent == "entrance":
        stars = [
            (0.14, 0.22, 0.026, 0.0, (246, 214, 132)),
            (0.86, 0.20, 0.028, 1.5, (214, 186, 250)),
            (0.18, 0.62, 0.020, 3.0, (246, 214, 132)),
            (0.84, 0.56, 0.022, 4.4, (255, 244, 210)),
            (0.50, 0.07, 0.020, 2.2, (248, 222, 148)),
        ]
    else:
        stars = [
            (0.14, 0.24, 0.022, 0.0, (220, 184, 114)),
            (0.86, 0.20, 0.024, 2.1, (140, 152, 228)),
            (0.88, 0.40, 0.015, 4.2, (204, 170, 228)),
            (0.13, 0.44, 0.014, 1.2, (156, 168, 232)),
        ]

    for sx, sy, sr, offset, rgb in stars:
        pulse = 0.55 + 0.45 * math.sin(phase + offset)
        cx, cy = sx * w, sy * h
        r = sr * w * (0.72 + 0.36 * pulse)
        inner = r * 0.26
        pts = [
            (cx, cy - r), (cx + inner, cy - inner),
            (cx + r, cy), (cx + inner, cy + inner),
            (cx, cy + r), (cx - inner, cy + inner),
            (cx - r, cy), (cx - inner, cy - inner),
        ]
        a = int(125 + 115 * pulse)
        draw.polygon(pts, fill=(rgb[0], rgb[1], rgb[2], a))
        draw.ellipse((cx - inner * 0.7, cy - inner * 0.7, cx + inner * 0.7, cy + inner * 0.7), fill=(255, 252, 248, min(255, a + 30)))

    return np.array(Image.alpha_composite(im, overlay), dtype=np.uint8)


def save_animated_webp(
    frames_rgba: list[np.ndarray],
    durations_ms: list[int],
    output_path: Path,
    quality: int = 93,
    rgb_opaque: bool = False,
) -> tuple[int, int]:
    """Export animated WebP with quality=93 + minimize_size=True and strict <= 4 MiB guard."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pil_frames = [
        Image.fromarray(f[:, :, :3], mode="RGB") if rgb_opaque else Image.fromarray(f, mode="RGBA")
        for f in frames_rgba
    ]

    q = quality
    while q >= 72:
        pil_frames[0].save(
            output_path,
            format="WEBP",
            save_all=True,
            append_images=pil_frames[1:],
            duration=durations_ms,
            loop=0,
            quality=q,
            method=4,
            minimize_size=True,
        )
        size = output_path.stat().st_size
        if size <= MAX_WEBP_BYTES:
            return size, q
        q -= 3

    return output_path.stat().st_size, q


def compute_cumulative_phases(durations_ms: list[int]) -> list[float]:
    """Compute closed-loop phase [0, 2pi) strictly from cumulative elapsed duration."""
    total = float(sum(durations_ms))
    phases: list[float] = []
    acc = 0.0
    for dur in durations_ms:
        phases.append(2.0 * math.pi * (acc / total))
        acc += float(dur)
    return phases


def prepare_home_background_2k(src_path: Path, dst_webp: Path) -> np.ndarray:
    """Prepare 2560x1600 Home static background preserving left/right pillows and fading cleanly to #FAF6F2."""
    im = Image.open(src_path).convert("RGB")
    sw, sh = im.size
    target_w, target_h = 2560, 1600

    # Reuse already-prepared 2560x1600 Home backdrop without double-cropping
    if (sw, sh) == (target_w, target_h):
        arr = np.array(im, dtype=np.uint8)
        if src_path.resolve() != dst_webp.resolve():
            dst_webp.parent.mkdir(parents=True, exist_ok=True)
            im.save(dst_webp, format="WEBP", quality=93, method=4)
        return arr

    # Scale horizontally to full 2560 width so left & right knitted pillows & yarn balls are never cropped!
    scale = target_w / float(sw)
    nw, nh = target_w, int(round(sh * scale))
    scaled = np.array(im.resize((nw, nh), Image.Resampling.LANCZOS), dtype=np.uint8)

    canvas = np.broadcast_to(FELT_MILK_RGB, (target_h, target_w, 3)).copy()
    # Shift slightly upward so the central knitted pillow sits at ~26%-40% (right under doll 7%-39%, above 41%-46% greeting pill)
    crop_top = 82 if nh >= 1400 else 0
    usable_h = min(nh - crop_top, target_h)
    canvas[0:usable_h, :, :] = scaled[crop_top:crop_top + usable_h, :, :]

    # Smoothly fade bottom 64%-84% into exact #FAF6F2 so 72%-100% matches native Antigravity fade mask invisibly
    y0 = int(target_h * 0.64)
    y1 = int(target_h * 0.84)
    ys = np.linspace(0.0, 1.0, y1 - y0, dtype=np.float32)[:, None, None]
    # Smoothstep curve
    t = ys * ys * (3.0 - 2.0 * ys)
    region = canvas[y0:y1, :, :].astype(np.float32)
    canvas[y0:y1, :, :] = np.clip(region * (1.0 - t) + FELT_MILK_RGB.astype(np.float32) * t, 0, 255).astype(np.uint8)
    canvas[y1:, :, :] = FELT_MILK_RGB

    dst_webp.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(canvas, mode="RGB").save(dst_webp, format="WEBP", quality=93, method=4)
    return canvas


def prepare_chat_background_2k(src_path: Path, dst_webp: Path) -> np.ndarray:
    """Prepare 2400x1800 Chat static background keeping crisp felt texture and 4-corner macaron halos."""
    im = Image.open(src_path).convert("RGB")
    sw, sh = im.size
    target_w, target_h = 2400, 1800
    if (sw, sh) == (target_w, target_h):
        arr = np.array(im, dtype=np.uint8)
        if src_path.resolve() != dst_webp.resolve():
            dst_webp.parent.mkdir(parents=True, exist_ok=True)
            im.save(dst_webp, format="WEBP", quality=93, method=4)
        return arr
    scale = max(target_w / sw, target_h / sh)
    nw, nh = int(round(sw * scale)), int(round(sh * scale))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - target_w) // 2
    top = (nh - target_h) // 2
    im = im.crop((left, top, left + target_w, top + target_h))
    arr = np.array(im, dtype=np.uint8)
    dst_webp.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst_webp, format="WEBP", quality=93, method=4)
    return arr


def add_contact_shadow(bg_rgb: np.ndarray, dest_box: tuple[int, int, int, int], strength: float = 0.16) -> np.ndarray:
    """Bake a soft plush grounding contact shadow on the cushion directly beneath the seated doll."""
    out = bg_rgb.astype(np.float32).copy()
    x0, y0, dw, dh = dest_box
    bh, bw = out.shape[:2]
    shadow = np.zeros((bh, bw), dtype=np.float32)
    cx = int(x0 + dw * 0.49)
    cy = int(y0 + dh * 0.905)
    rx = max(12, int(dw * 0.29))
    ry = max(6, int(dh * 0.055))
    cv2.ellipse(shadow, (cx, cy), (rx, ry), 0, 0, 360, 1.0, -1)
    k = max(15, (int(dw * 0.09) | 1))
    shadow = cv2.GaussianBlur(shadow, (k, k), k * 0.25)
    # Warm plum-gray felt shadow tint
    tint = np.array([72.0, 56.0, 92.0], dtype=np.float32)
    s3 = (shadow * strength)[:, :, None]
    out = out * (1.0 - s3) + tint[None, None, :] * s3
    return np.clip(out, 0, 255).astype(np.uint8)


def compose_scene_frames(
    bg_rgb: np.ndarray,
    doll_frames_rgba: list[np.ndarray],
    dest_box: tuple[int, int, int, int],
) -> list[np.ndarray]:
    """Composite transparent doll frames onto static 2K background with bit-exact static exterior pixels."""
    x0, y0, dw, dh = dest_box
    bh, bw = bg_rgb.shape[:2]
    grounded_bg = add_contact_shadow(bg_rgb, dest_box, strength=0.15)
    base_rgba = np.dstack([grounded_bg, np.full((bh, bw), 255, dtype=np.uint8)])

    cx0, cy0 = max(0, x0), max(0, y0)
    cx1, cy1 = min(bw, x0 + dw), min(bh, y0 + dh)
    sx0, sy0 = cx0 - x0, cy0 - y0
    sx1, sy1 = sx0 + (cx1 - cx0), sy0 + (cy1 - cy0)

    out_frames: list[np.ndarray] = []
    bg_roi = grounded_bg[cy0:cy1, cx0:cx1].astype(np.float32)

    for df in doll_frames_rgba:
        resized = cv2.resize(df, (dw, dh), interpolation=cv2.INTER_LANCZOS4)
        patch = resized[sy0:sy1, sx0:sx1]
        a = patch[:, :, 3:4].astype(np.float32) / 255.0
        comp = np.clip(patch[:, :, :3].astype(np.float32) * a + bg_roi * (1.0 - a), 0, 255).astype(np.uint8)
        frame = base_rgba.copy()
        frame[cy0:cy1, cx0:cx1, :3] = comp
        out_frames.append(frame)
    return out_frames


def write_native_theme_presets(plugin_root: Path, outfit_id: str) -> None:
    """Generate native light theme JSON presets for the outfit from its palette (or verified base palette)."""
    pure_path = plugin_root / "themes" / "witch-fumo-pure.json"
    base = json.loads(pure_path.read_text(encoding="utf-8"))
    reg_path = plugin_root / "outfits.json"
    reg = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.exists() else {}
    outfit = next((o for o in reg.get("outfits", []) if o.get("id") == outfit_id), None)

    light_palette = (outfit or {}).get("palette", {}).get("light", {})
    seeds = {**base["seeds"], **light_palette.get("seeds", {})}
    syntax = {**base["syntax"], **light_palette.get("syntax", {})}
    stitch = {"src": "assets/chat-column-stitch.svg", "rendering": "auto", "opacity": 0.92}

    if outfit_id == "classic-witch":
        presets = [
            ("witch-fumo-live", "经典魔女 Fumo · 小衣橱联动", "hat_on", "smooth"),
            ("witch-fumo-hat-smooth", "经典魔女 Fumo · 戴帽 Smooth", "hat_on", "smooth"),
            ("witch-fumo-hat-stopmotion", "经典魔女 Fumo · 戴帽 定格", "hat_on", "stopmotion"),
            ("witch-fumo-nohat-smooth", "经典魔女 Fumo · 摘帽 Smooth", "hat_off", "smooth"),
            ("witch-fumo-nohat-stopmotion", "经典魔女 Fumo · 摘帽 定格", "hat_off", "stopmotion"),
        ]
    else:
        display_name = (outfit or {}).get("name") or outfit_id
        variants = list(((outfit or {}).get("variants") or {"default": {}}).keys())
        presets = []
        for variant in variants:
            v_suffix = "" if variant == "default" else f"-{variant.replace('_', '')}"
            v_label = "" if variant == "default" else (" 戴帽" if variant == "hat_on" else " 摘帽")
            presets.append((f"witch-fumo-{outfit_id}{v_suffix}-smooth", f"{display_name} Fumo ·{v_label} Smooth".replace("· ", "· "), variant, "smooth"))
            presets.append((f"witch-fumo-{outfit_id}{v_suffix}-stopmotion", f"{display_name} Fumo ·{v_label} 定格".replace("· ", "· "), variant, "stopmotion"))

    for tid, label, variant, anim in presets:
        home_rel = f"assets/composed/{outfit_id}/{variant}-home-{anim}.webp"
        chat_rel = f"assets/composed/{outfit_id}/{variant}-chat-{anim}.webp"
        if not (plugin_root / home_rel).exists() or not (plugin_root / chat_rel).exists():
            continue
        payload = {
            "id": tid,
            "label": label,
            "mode": "light",
            "seeds": seeds,
            "syntax": syntax,
            "wallpapers": {
                "home": {"src": home_rel, "rendering": "auto", "opacity": 1},
                "chat": {"src": chat_rel, "rendering": "auto", "opacity": 1},
                "chatColumn": stitch,
            },
        }
        out_path = plugin_root / "themes" / f"{tid}.json"
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"  -> wrote theme preset: {out_path.name}")


def build_variant(args: argparse.Namespace) -> None:
    plugin_root = Path(__file__).resolve().parent.parent
    outfit_dir = plugin_root / "assets" / "outfits" / args.outfit_id / args.variant
    composed_dir = plugin_root / "assets" / "composed" / args.outfit_id
    bg_dir = plugin_root / "assets" / "backgrounds"
    outfit_dir.mkdir(parents=True, exist_ok=True)
    composed_dir.mkdir(parents=True, exist_ok=True)
    bg_dir.mkdir(parents=True, exist_ok=True)

    eye_roi = tuple(float(v) for v in args.eye_roi.split(","))
    face_roi = tuple(float(v) for v in args.face_roi.split(","))
    tail_anchor = tuple(float(v) for v in args.tail_anchor.split(","))

    print(f"[1/5] Extracting unified-frame master cutout ({args.variant}): {args.master}")
    master_raw = extract_foreground_rgba(load_rgba(Path(args.master)), bg_key=args.bg_key)
    if args.reference_doll and Path(args.reference_doll).exists():
        ref_rgba = extract_foreground_rgba(load_rgba(Path(args.reference_doll)), bg_key="auto")
        master = normalize_master_to_reference(
            master_raw,
            ref_rgba,
            target_size=args.doll_size,
            is_hat_on=(args.variant == "hat_on"),
        )
        print(f"  -> normalized master against reference doll: {args.reference_doll}")
    else:
        master = place_in_unified_square(master_raw, target_size=args.doll_size)

    reuse_dir = Path(args.reuse_expressions_from) if args.reuse_expressions_from else None

    # Four blink stages via ECC subpixel alignment
    blink_stages = [master.copy(), master.copy(), master.copy(), master.copy()]
    if args.blink_sheet and Path(args.blink_sheet).exists():
        print(f"[2/5] Running ECC subpixel blink alignment: {args.blink_sheet}")
        quads = split_2x2_grid(load_rgba(Path(args.blink_sheet)))
        for idx in range(4):
            q_cut = extract_foreground_rgba(quads[idx], bg_key=args.bg_key)
            blink_stages[idx] = master.copy() if idx == 0 else ecc_align_patch(master, q_cut, eye_roi, feather_px=11)
    elif reuse_dir and (reuse_dir / "idle-smooth.webp").exists():
        print(f"[2/5] Transferring 4-stage blink expressions via ECC from: {reuse_dir / 'idle-smooth.webp'}")
        idle_ref = reuse_dir / "idle-smooth.webp"
        # SMOOTH_SPEC blink frames: 0=open, 24=35% close, 25=75% crescent, 26=100% closed
        for stage_idx, frame_no in ((1, 24), (2, 25), (3, 26)):
            donor = load_rgba(idle_ref, frame_idx=frame_no)
            blink_stages[stage_idx] = ecc_align_patch(master, donor, eye_roi, feather_px=11, skip_prealign=True)
    else:
        print("[2/5] No blink sheet provided; keeping open-eye master across blink stages.")

    # Click reactions & two-stage combo eyeroll Easter egg
    reaction_masters: dict[str, np.ndarray] = {
        "smug": blink_stages[2].copy(),
        "pout": master.copy(),
        "shy": blink_stages[1].copy(),
        "happy": blink_stages[3].copy(),
        "eyeroll_lead": blink_stages[2].copy(),
        "eyeroll": blink_stages[2].copy(),
    }
    if args.reactions_sheet and Path(args.reactions_sheet).exists():
        print(f"[2.5/5] Running ECC alignment for 2x2 click reactions: {args.reactions_sheet}")
        r_quads = split_2x2_grid(load_rgba(Path(args.reactions_sheet)))
        for name, q in zip(["smug", "pout", "shy", "happy"], r_quads):
            q_cut = extract_foreground_rgba(q, bg_key=args.bg_key)
            reaction_masters[name] = ecc_align_patch(master, q_cut, face_roi, feather_px=14)
    elif reuse_dir:
        print(f"[2.5/5] Transferring click reactions via ECC from: {reuse_dir}")
        for name in ("smug", "pout", "shy", "happy"):
            rp = reuse_dir / f"react-{name}.webp"
            if rp.exists():
                reaction_masters[name] = ecc_align_patch(
                    master, load_rgba(rp, frame_idx=0), face_roi, feather_px=14, skip_prealign=True
                )

    if args.eyeroll_lead and Path(args.eyeroll_lead).exists():
        print(f"[2.6/5] Running ECC alignment for half-moon deadpan lead-in: {args.eyeroll_lead}")
        el_cut = extract_foreground_rgba(load_rgba(Path(args.eyeroll_lead)), bg_key=args.bg_key)
        reaction_masters["eyeroll_lead"] = ecc_align_patch(master, el_cut, face_roi, feather_px=14)
    elif reuse_dir and (reuse_dir / "react-eyeroll.webp").exists():
        print(f"[2.6/5] Transferring eyeroll lead-in via ECC from: {reuse_dir / 'react-eyeroll.webp'}")
        reaction_masters["eyeroll_lead"] = ecc_align_patch(
            master, load_rgba(reuse_dir / "react-eyeroll.webp", frame_idx=0), face_roi, feather_px=14, skip_prealign=True
        )

    if args.eyeroll and Path(args.eyeroll).exists():
        print(f"[2.7/5] Running ECC alignment for full exasperated eyeroll Easter egg: {args.eyeroll}")
        e_cut = extract_foreground_rgba(load_rgba(Path(args.eyeroll)), bg_key=args.bg_key)
        reaction_masters["eyeroll"] = ecc_align_patch(master, e_cut, face_roi, feather_px=14)
        if not (args.eyeroll_lead and Path(args.eyeroll_lead).exists()):
            reaction_masters["eyeroll_lead"] = reaction_masters["eyeroll"].copy()
    elif reuse_dir and (reuse_dir / "react-eyeroll.webp").exists():
        print(f"[2.7/5] Transferring full eyeroll via ECC from: {reuse_dir / 'react-eyeroll.webp'} (frame 14)")
        reaction_masters["eyeroll"] = ecc_align_patch(
            master, load_rgba(reuse_dir / "react-eyeroll.webp", frame_idx=14), face_roi, feather_px=14, skip_prealign=True
        )

    # Pre-split cloak-isolated tail & body layers once per blink/reaction face
    blink_layers = [extract_tail_and_body_layers(s) for s in blink_stages]
    react_layers = {k: extract_tail_and_body_layers(v) for k, v in reaction_masters.items()}

    # Render Smooth (36-frame) & Stopmotion (12-frame) transparent doll overlays
    print("[3/5] Rendering LANCZOS4 single-step elastic Smooth & Stopmotion overlays (2-layer tail rig)...")
    smooth_durations = [d for _, d in SMOOTH_SPEC]
    smooth_phases = compute_cumulative_phases(smooth_durations)
    smooth_doll_frames = [
        draw_sparkles(
            elastic_warp_frame(blink_stages[stage], phase, preset="idle", tail_anchor=tail_anchor, layers=blink_layers[stage]),
            phase,
        )
        for (stage, _), phase in zip(SMOOTH_SPEC, smooth_phases)
    ]
    sz, q = save_animated_webp(smooth_doll_frames, smooth_durations, outfit_dir / "idle-smooth.webp", quality=93)
    print(f"  -> idle-smooth.webp: {sz / 1024 / 1024:.2f} MiB (q={q}, frames={len(smooth_doll_frames)})")

    stop_durations = [d for _, d in STOPMOTION_SPEC]
    stop_phases = compute_cumulative_phases(stop_durations)
    stop_doll_frames = [
        draw_sparkles(
            elastic_warp_frame(blink_stages[stage], phase, preset="idle", tail_anchor=tail_anchor, layers=blink_layers[stage]),
            phase,
        )
        for (stage, _), phase in zip(STOPMOTION_SPEC, stop_phases)
    ]
    sz, q = save_animated_webp(stop_doll_frames, stop_durations, outfit_dir / "idle-stopmotion.webp", quality=93)
    print(f"  -> idle-stopmotion.webp: {sz / 1024 / 1024:.2f} MiB (q={q}, frames={len(stop_doll_frames)})")

    # Render interactive reaction WebP overlays
    print("[4/5] Rendering click reactions & combo eyeroll Easter egg overlays...")
    react_specs: dict[str, tuple[int, int]] = {
        "smug": (22, 65),
        "pout": (22, 65),
        "shy": (24, 62),
        "happy": (22, 64),
        "eyeroll": (28, 64),
    }
    for r_name, (n_frames, dur) in react_specs.items():
        durs = [dur] * n_frames
        phases = compute_cumulative_phases(durs)
        frames: list[np.ndarray] = []
        for idx, ph in enumerate(phases):
            face_key = "eyeroll_lead" if (r_name == "eyeroll" and idx < 5) else r_name
            frames.append(
                draw_sparkles(
                    elastic_warp_frame(
                        reaction_masters[face_key], ph, preset=r_name, tail_anchor=tail_anchor, layers=react_layers[face_key]
                    ),
                    ph,
                    accent=r_name,
                )
            )
        out_p = outfit_dir / f"react-{r_name}.webp"
        sz, q = save_animated_webp(frames, durs, out_p, quality=91)
        print(f"  -> {out_p.name}: {sz / 1024:.1f} KiB (q={q}, frames={n_frames})")

    # Optional dedicated entrance pose animated WebP (for Star-5 Chibi arrival choreography)
    if args.entrance and Path(args.entrance).exists():
        print(f"[4.5/5] Rendering dedicated entrance animation: {args.entrance}")
        ent_raw = extract_foreground_rgba(load_rgba(Path(args.entrance)), bg_key=args.bg_key)
        ent_sq = prealign_donor_to_master(master, ent_raw)
        ent_layers = extract_tail_and_body_layers(ent_sq)
        ent_n, ent_dur = 24, 64
        ent_durs = [ent_dur] * ent_n
        ent_phases = compute_cumulative_phases(ent_durs)
        ent_frames = [
            draw_sparkles(
                elastic_warp_frame(ent_sq, ph, preset="entrance", tail_anchor=tail_anchor, layers=ent_layers),
                ph,
                accent="entrance",
            )
            for ph in ent_phases
        ]
        ent_p = outfit_dir / "entrance.webp"
        sz, q = save_animated_webp(ent_frames, ent_durs, ent_p, quality=91)
        print(f"  -> {ent_p.name}: {sz / 1024:.1f} KiB (q={q}, frames={ent_n})")

    # Compose 2K Home (2560x1600) & Chat (2400x1800) native theme wallpapers
    print("[5/5] Composing 2K Home (2560x1600) and Chat (2400x1800) animated wallpapers...")
    if args.home_bg and Path(args.home_bg).exists():
        home_bg = prepare_home_background_2k(Path(args.home_bg), bg_dir / "home-2k.webp")
        # In unified square canvas, doll occupies y=[0.079..0.931] -> span=0.852.
        # Map doll visible span strictly onto Home vertical 7.2%..38.8% (top=115px, boots=621px on knitted pillow).
        visible_span = 0.852
        target_visible_h = int(round(1600 * (0.388 - 0.072)))  # 506 px
        doll_h = int(round(target_visible_h / visible_span))   # 594 px
        doll_w = doll_h
        hx = (2560 - doll_w) // 2
        hy = int(round(1600 * 0.072 - doll_h * 0.079))         # 68 px -> hat tip at 115px (7.2%), boots at 621px (38.8%)!

        home_smooth = compose_scene_frames(home_bg, smooth_doll_frames, (hx, hy, doll_w, doll_h))
        sz, q = save_animated_webp(
            home_smooth, smooth_durations, composed_dir / f"{args.variant}-home-smooth.webp", quality=93, rgb_opaque=True
        )
        print(f"  -> {args.variant}-home-smooth.webp: {sz / 1024 / 1024:.2f} MiB (q={q})")

        home_stop = compose_scene_frames(home_bg, stop_doll_frames, (hx, hy, doll_w, doll_h))
        sz, q = save_animated_webp(
            home_stop, stop_durations, composed_dir / f"{args.variant}-home-stopmotion.webp", quality=93, rgb_opaque=True
        )
        print(f"  -> {args.variant}-home-stopmotion.webp: {sz / 1024 / 1024:.2f} MiB (q={q})")

    if args.chat_bg and Path(args.chat_bg).exists():
        chat_bg = prepare_chat_background_2k(Path(args.chat_bg), bg_dir / "chat-2k.webp")
        # Bottom-right safe zone: right of center 65% reading column, cleanly above composer
        cd_h = int(round(1800 * 0.345))  # 621 px canvas -> ~530 px visible height
        cd_w = cd_h
        cx = int(round(2400 * 0.985)) - cd_w
        cy = int(round(1800 * 0.885)) - cd_h

        chat_smooth = compose_scene_frames(chat_bg, smooth_doll_frames, (cx, cy, cd_w, cd_h))
        sz, q = save_animated_webp(
            chat_smooth, smooth_durations, composed_dir / f"{args.variant}-chat-smooth.webp", quality=93, rgb_opaque=True
        )
        print(f"  -> {args.variant}-chat-smooth.webp: {sz / 1024 / 1024:.2f} MiB (q={q})")

        chat_stop = compose_scene_frames(chat_bg, stop_doll_frames, (cx, cy, cd_w, cd_h))
        sz, q = save_animated_webp(
            chat_stop, stop_durations, composed_dir / f"{args.variant}-chat-stopmotion.webp", quality=93, rgb_opaque=True
        )
        print(f"  -> {args.variant}-chat-stopmotion.webp: {sz / 1024 / 1024:.2f} MiB (q={q})")

    if args.register:
        register_outfit(plugin_root, args)
    if args.generate_themes:
        write_native_theme_presets(plugin_root, args.outfit_id)


def register_outfit(plugin_root: Path, args: argparse.Namespace) -> None:
    """Upsert outfit entry into outfits.json so Stage 2 additions require zero code changes."""
    reg_path = plugin_root / "outfits.json"
    reg: dict[str, Any] = json.loads(reg_path.read_text(encoding="utf-8"))
    outfits: list[dict[str, Any]] = reg.setdefault("outfits", [])
    entry = next((o for o in outfits if o["id"] == args.outfit_id), None)
    if entry is None:
        entry = {
            "id": args.outfit_id,
            "name": args.outfit_name or args.outfit_id,
            "subtitle": args.outfit_subtitle or "自定义扩充服装",
            "enabled": True,
            "supportsHatToggle": bool(args.supports_hat_toggle),
            "defaultHatOn": args.variant == "hat_on",
            "badgeColor": "#5A5299",
            "variants": {},
        }
        outfits.append(entry)

    oid = args.outfit_id
    v = args.variant
    entry["enabled"] = True
    if args.outfit_name:
        entry["name"] = args.outfit_name
    if args.outfit_subtitle:
        entry["subtitle"] = args.outfit_subtitle
    variant_payload: dict[str, Any] = {
        "label": "戴帽" if v == "hat_on" else ("摘帽" if v == "hat_off" else "默认"),
        "overlay": {
            "smooth": f"assets/outfits/{oid}/{v}/idle-smooth.webp",
            "stopmotion": f"assets/outfits/{oid}/{v}/idle-stopmotion.webp",
            "reactions": {
                "smug": {"label": "得意眯眼笑", "src": f"assets/outfits/{oid}/{v}/react-smug.webp", "durationMs": 1450},
                "pout": {"label": "微微鼓脸抖猫耳", "src": f"assets/outfits/{oid}/{v}/react-pout.webp", "durationMs": 1450},
                "shy": {"label": "害羞脸红晃尾巴", "src": f"assets/outfits/{oid}/{v}/react-shy.webp", "durationMs": 1500},
                "happy": {"label": "开心轻弹跳起", "src": f"assets/outfits/{oid}/{v}/react-happy.webp", "durationMs": 1400},
                "eyeroll": {"label": "嫌弃翻白眼", "src": f"assets/outfits/{oid}/{v}/react-eyeroll.webp", "durationMs": 1800},
            },
        },
    }
    if (plugin_root / f"assets/outfits/{oid}/{v}/entrance.webp").exists():
        variant_payload["overlay"]["entrance"] = {
            "label": "星辉登场",
            "src": f"assets/outfits/{oid}/{v}/entrance.webp",
            "durationMs": 1550,
        }
    entry.setdefault("variants", {})[v] = variant_payload
    reg_path.write_text(json.dumps(reg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated registry: {reg_path}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Build layered Fumo plush animated WebP assets.")
    p.add_argument("--outfit-id", required=True, help="Outfit identifier in outfits.json (e.g. classic-witch)")
    p.add_argument("--variant", required=True, choices=["hat_on", "hat_off", "default"], help="Variant key")
    p.add_argument("--master", required=True, help="Path to high-res master doll image")
    p.add_argument("--blink-sheet", default="", help="Path to 2x2 four-stage blink sequence image")
    p.add_argument("--reactions-sheet", default="", help="Path to 2x2 click reactions sheet (smug/pout/shy/happy)")
    p.add_argument("--eyeroll-lead", default="", help="Optional deadpan half-moon lead-in expression image")
    p.add_argument("--eyeroll", default="", help="Path to combo eyeroll expression image")
    p.add_argument("--entrance", default="", help="Optional dedicated entrance pose image for arrival animation")
    p.add_argument("--home-bg", default="", help="Path to static 2K Home background image")
    p.add_argument("--chat-bg", default="", help="Path to static 2K Chat background image")
    p.add_argument("--bg-key", default="auto", choices=["auto", "green", "white"], help="Backdrop cutout mode")
    p.add_argument("--reference-doll", default="", help="Reference Fumo WebP/PNG to normalize framing & scale")
    p.add_argument("--reuse-expressions-from", default="", help="Outfit variant dir to transfer blink & reaction faces via ECC")
    p.add_argument("--doll-size", type=int, default=820, help="Square pixel resolution of transparent doll overlay")
    p.add_argument("--eye-roi", default="0.36,0.41,0.64,0.55", help="Normalized x0,y0,x1,y1 ROI for blink ECC")
    p.add_argument("--face-roi", default="0.35,0.38,0.65,0.60", help="Normalized x0,y0,x1,y1 ROI for reaction ECC")
    p.add_argument("--tail-anchor", default="0.24,0.81", help="Normalized x,y anchor of cat tail for wag warp")
    p.add_argument("--register", action="store_true", help="Upsert outfit into outfits.json")
    p.add_argument("--generate-themes", action="store_true", help="Regenerate native theme JSON presets")
    p.add_argument("--outfit-name", default="", help="Display name when registering a new outfit")
    p.add_argument("--outfit-subtitle", default="", help="Subtitle when registering a new outfit")
    p.add_argument("--supports-hat-toggle", action="store_true", help="Enable hat toggle in outfits.json")
    return p.parse_args()


if __name__ == "__main__":
    build_variant(parse_args())
