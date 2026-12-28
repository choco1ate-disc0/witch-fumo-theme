# 魔女 Fumo 主题与悬浮桌宠 (`witch-fumo-theme` v1.4.0)

一套面向 Antigravity 的毛绒 Fumo 深浅双模式 2K 纯背景壁纸主题与独立 Windows 透明悬浮桌宠。内置 6 套 Fumo 换装、★5 满星解锁的 Q 版经典魔女形象、8 款手绘质感星级点缀外饰以及连击点赞养成系统，全部 7 套服装的 14 组明暗配色均通过 WCAG AA 对比度校验。

## 目录结构

- **明暗主题预设**：`themes/witch-fumo-light.json`、`themes/witch-fumo-dark.json`
  - 统一显示为 `魔女 Fumo 主题`，随系统深浅模式自动切换对应 2K 纯背景壁纸与毛绒虚线阅读栏缝边。
  - 在悬浮桌宠的小衣橱切换服装或开启「纯净模式」时，自动同步更新明暗两套主题的点缀色与壁纸开关。
- **2K 静态纯背景壁纸**：`assets/backgrounds/`
  - 浅色：`home-2k.webp`（`2560×1600`）、`chat-2k.webp`（`2400×1800`）
  - 暗色：`home-2k-dark.webp`（`2560×1600`）、`chat-2k-dark.webp`（`2400×1800`）
- **独立 Windows 透明悬浮桌宠**：`desktop-pet/`
  - 模块化三文件架构：`pet_core.py`（核心配置/星级/额度/音效）、`wardrobe_ui.py`（三标签页毛毡小衣橱）、`fumo_pet.py`（主窗渲染/软绒物理/点赞养成/入口）。
  - 双击 `desktop-pet/启动魔女Fumo桌宠.vbs` 无黑框启动；像素级透明穿透、软绒回弹手感、换装 Q 弹「duang」出场、60fps 实时尺寸缩放、4.5 秒连击点赞与无限星级养成（`★×n`）。
- **资产与脚本**：`outfits.json`、`assets/outfits/`、`assets/accessories/`、`assets/sounds/`、`scripts/`

## 扩充与校验

生成 8 款手绘质感透明外饰 PNG：

```powershell
uv run --python 3.12 --with pyside6-essentials --with pillow .\scripts\generate_accessories.py
```

扩充新服装透明动效叠加层（支持 `--reuse-expressions-from` 复用既有 Fumo 表情）：

```powershell
uv run --python 3.12 --with pillow --with opencv-python-headless --with numpy `
  .\scripts\build_outfit.py `
  --outfit-id <new-outfit-id> `
  --variant default `
  --master .\raw\master.png `
  --bg-key green `
  --reuse-expressions-from .\assets\outfits\classic-witch\hat_off `
  --register
```

运行全项 WCAG AA 对比度与资产体积校验：

```powershell
uv run --python 3.12 --with pillow .\scripts\verify_wcag.py
```
