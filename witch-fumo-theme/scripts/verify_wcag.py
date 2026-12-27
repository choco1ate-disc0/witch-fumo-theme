#!/usr/bin/env python3
"""Verify WCAG AA contrast ratios for all theme JSON files and validate WebP assets."""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from PIL import Image

MAX_WEBP_BYTES = 4 * 1024 * 1024
MAX_SVG_BYTES = 512 * 1024


def strip_jsonc(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)//.*$", "", text)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    return text


def hex_to_rgb(color: str) -> tuple[int, int, int, float]:
    c = color.strip().lstrip("#")
    if len(c) == 3:
        r, g, b = (int(ch * 2, 16) for ch in c)
        return r, g, b, 1.0
    if len(c) == 6:
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), 1.0
    if len(c) == 8:
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), int(c[6:8], 16) / 255.0
    raise ValueError(f"Unsupported color format: {color}")


def blend(fg: tuple[int, int, int, float], bg: tuple[int, int, int, float]) -> tuple[int, int, int]:
    a = fg[3]
    return (
        round(fg[0] * a + bg[0] * (1.0 - a)),
        round(fg[1] * a + bg[1] * (1.0 - a)),
        round(fg[2] * a + bg[2] * (1.0 - a)),
    )


def luminance(rgb: tuple[int, int, int]) -> float:
    def channel(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else math.pow((s + 0.055) / 1.055, 2.4)

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    l1, l2 = luminance(c1), luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def check_theme(theme_path: Path, plugin_root: Path) -> list[str]:
    errors: list[str] = []
    data = json.loads(strip_jsonc(theme_path.read_text(encoding="utf-8")))
    seeds = data.get("seeds", {})
    syntax = data.get("syntax", {})

    bg = hex_to_rgb(seeds["background"])
    card = hex_to_rgb(seeds.get("card", seeds["background"]))
    bg_rgb = blend(bg, (255, 255, 255, 1.0))
    card_rgb = blend(card, bg_rgb + (1.0,))

    def assert_pair(name: str, fg_hex: str, surface_name: str, surface_rgb: tuple[int, int, int], minimum: float) -> None:
        fg_rgb = blend(hex_to_rgb(fg_hex), surface_rgb + (1.0,))
        ratio = contrast_ratio(fg_rgb, surface_rgb)
        status = "PASS" if ratio >= minimum else "FAIL"
        print(f"  [{status}] {name:24s} on {surface_name:10s}: {ratio:5.2f}:1 (min {minimum:.1f}:1) {fg_hex}")
        if ratio < minimum:
            errors.append(f"{theme_path.name}: {name} on {surface_name} = {ratio:.2f}:1 < {minimum:.1f}:1")

    print(f"\nTheme: {theme_path.name} ({data.get('label')})")
    assert_pair("foreground", seeds["foreground"], "background", bg_rgb, 4.5)
    assert_pair("foreground", seeds["foreground"], "card", card_rgb, 4.5)
    prim_rgb = blend(hex_to_rgb(seeds["primary"]), bg_rgb + (1.0,))
    assert_pair("primaryForeground", seeds["primaryForeground"], "primary", prim_rgb, 4.5)

    for key, minimum in [
        ("codeForeground", 4.5),
        ("link", 4.5),
        ("success", 4.5),
        ("warning", 4.5),
        ("error", 4.5),
    ]:
        if key in seeds:
            assert_pair(key, seeds[key], "background", bg_rgb, minimum)
            assert_pair(key, seeds[key], "card", card_rgb, minimum)

    for token, color in syntax.items():
        minimum = 3.2 if token == "comment" else 4.5
        assert_pair(f"syntax.{token}", color, "background", bg_rgb, minimum)
        assert_pair(f"syntax.{token}", color, "card", card_rgb, minimum)

    wallpapers = data.get("wallpapers", {}) or {}
    for slot, cfg in wallpapers.items():
        if not cfg:
            continue
        rel = cfg.get("src", "")
        asset = (plugin_root / rel).resolve()
        if not asset.exists():
            errors.append(f"{theme_path.name}: wallpapers.{slot} missing file {rel}")
            continue
        size = asset.stat().st_size
        limit = MAX_SVG_BYTES if asset.suffix.lower() == ".svg" else MAX_WEBP_BYTES
        if size > limit:
            errors.append(f"{theme_path.name}: wallpapers.{slot} ({rel}) size {size} > {limit}")
        else:
            extra = ""
            if asset.suffix.lower() == ".webp":
                with Image.open(asset) as im:
                    extra = f" {im.size[0]}x{im.size[1]} frames={getattr(im, 'n_frames', 1)}"
            print(f"  [PASS] wallpapers.{slot:11s}: {rel} ({size / 1024:.1f} KiB{extra})")

    return errors


def check_all_assets(plugin_root: Path) -> list[str]:
    errors: list[str] = []
    print("\nAll WebP & SVG Asset Checks:")
    for p in sorted((plugin_root / "assets").rglob("*")):
        if not p.is_file():
            continue
        size = p.stat().st_size
        rel = p.relative_to(plugin_root)
        if p.suffix.lower() == ".webp":
            with Image.open(p) as im:
                w, h = im.size
                frames = getattr(im, "n_frames", 1)
                mode = im.mode
            ok = size <= MAX_WEBP_BYTES
            print(f"  [{'PASS' if ok else 'FAIL'}] {str(rel):54s} {size / 1024 / 1024:5.2f} MiB  {w}x{h}  frames={frames:2d}  mode={mode}")
            if not ok:
                errors.append(f"Asset {rel} exceeds 4 MiB ({size} bytes)")
        elif p.suffix.lower() == ".svg":
            ok = size <= MAX_SVG_BYTES
            print(f"  [{'PASS' if ok else 'FAIL'}] {str(rel):54s} {size / 1024:5.1f} KiB  SVG")
            if not ok:
                errors.append(f"SVG {rel} exceeds 512 KiB ({size} bytes)")
    return errors


def check_palette_dict(title: str, seeds: dict, syntax: dict) -> list[str]:
    errors: list[str] = []
    bg = hex_to_rgb(seeds["background"])
    card = hex_to_rgb(seeds.get("card", seeds["background"]))
    bg_rgb = blend(bg, (255, 255, 255, 1.0))
    card_rgb = blend(card, bg_rgb + (1.0,))

    def assert_pair(name: str, fg_hex: str, surface_name: str, surface_rgb: tuple[int, int, int], minimum: float) -> None:
        fg_rgb = blend(hex_to_rgb(fg_hex), surface_rgb + (1.0,))
        ratio = contrast_ratio(fg_rgb, surface_rgb)
        status = "PASS" if ratio >= minimum else "FAIL"
        print(f"  [{status}] {name:24s} on {surface_name:10s}: {ratio:5.2f}:1 (min {minimum:.1f}:1) {fg_hex}")
        if ratio < minimum:
            errors.append(f"{title}: {name} on {surface_name} = {ratio:.2f}:1 < {minimum:.1f}:1")

    print(f"\nPalette: {title}")
    assert_pair("foreground", seeds["foreground"], "background", bg_rgb, 4.5)
    assert_pair("foreground", seeds["foreground"], "card", card_rgb, 4.5)
    prim_rgb = blend(hex_to_rgb(seeds["primary"]), bg_rgb + (1.0,))
    assert_pair("primaryForeground", seeds["primaryForeground"], "primary", prim_rgb, 4.5)

    for key, minimum in [
        ("codeForeground", 4.5),
        ("link", 4.5),
        ("success", 4.5),
        ("warning", 4.5),
        ("error", 4.5),
    ]:
        if key in seeds:
            assert_pair(key, seeds[key], "background", bg_rgb, minimum)
            assert_pair(key, seeds[key], "card", card_rgb, minimum)

    for token, color in syntax.items():
        minimum = 3.2 if token == "comment" else 4.5
        assert_pair(f"syntax.{token}", color, "background", bg_rgb, minimum)
        assert_pair(f"syntax.{token}", color, "card", card_rgb, minimum)

    return errors


def check_outfit_palettes(plugin_root: Path) -> list[str]:
    errors: list[str] = []
    reg_path = plugin_root / "outfits.json"
    if not reg_path.exists():
        return errors
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    outfits = reg.get("outfits", [])
    base_outfit = next((o for o in outfits if o.get("id") == reg.get("defaultOutfitId")), outfits[0] if outfits else {})
    base_light = (base_outfit.get("palette") or {}).get("light") or {}
    base_dark = (base_outfit.get("palette") or {}).get("dark") or {}

    for outfit in outfits:
        pal = outfit.get("palette") or {}
        for mode, base in (("light", base_light), ("dark", base_dark)):
            override = pal.get(mode)
            if not override:
                continue
            merged_seeds = {**base.get("seeds", {}), **override.get("seeds", {})}
            merged_syntax = {**base.get("syntax", {}), **override.get("syntax", {})}
            errors.extend(check_palette_dict(f"outfits.json [{outfit.get('id')} / {mode}]", merged_seeds, merged_syntax))
    return errors


def main() -> int:
    plugin_root = Path(__file__).resolve().parent.parent
    errors: list[str] = []
    theme_files = sorted((plugin_root / "themes").glob("*.json"))
    if not theme_files:
        print("No theme files found yet.")
    for tf in theme_files:
        errors.extend(check_theme(tf, plugin_root))
    errors.extend(check_outfit_palettes(plugin_root))
    errors.extend(check_all_assets(plugin_root))
    print("\nSummary:", "ALL CHECKS PASSED" if not errors else f"{len(errors)} ERRORS")
    for err in errors:
        print("  ERROR:", err)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
