# 魔女 Fumo 主题与悬浮桌宠 (`witch-fumo-theme`)

一套面向 Antigravity 的精简毛绒 Fumo 深浅双模式纯背景壁纸主题与独立 Windows 透明悬浮桌宠，内置经典魔女、异域舞娘、日常学院三套服装，全部配色均通过 WCAG AA 对比度校验。

## 目录结构

- **明暗主题预设**：`themes/witch-fumo-light.json`、`themes/witch-fumo-dark.json`
  - 统一显示为 `魔女 Fumo 主题`，随系统深浅模式自动切换对应 2K 纯背景壁纸与毛绒虚线阅读栏缝边。
  - 在悬浮桌宠的小衣橱切换服装或勾选「纯净模式」时，自动同步更新明暗两套主题的点缀色与壁纸开关。
- **2K 静态纯背景壁纸**：`assets/backgrounds/`
  - 浅色：`home-2k.webp`（`2560×1600`）、`chat-2k.webp`（`2400×1800`）
  - 暗色：`home-2k-dark.webp`（`2560×1600`）、`chat-2k-dark.webp`（`2400×1800`）
- **独立 Windows 透明悬浮桌宠**：`desktop-pet/fumo_pet.py`
  - 双击 `desktop-pet/启动魔女Fumo桌宠.vbs` 无黑框启动；像素级透明鼠标穿透、果冻弹力手感、点击涟漪与音效、三套换装（含 36 帧 Smooth / 12 帧定格与 4 种点击表情 + 4 连击翻白眼彩蛋）、帽子开关自动锁定、套餐额度胶囊及「仅 Antigravity 在前台时显示」。
- **服装注册表与动效资产**：`outfits.json`、`assets/outfits/<outfit-id>/<variant>/*.webp`、`assets/sounds/*.wav`

## 扩充新服装与校验

扩充新服装透明动效叠加层：

```powershell
uv run --python 3.12 --with pillow --with opencv-python-headless --with numpy `
  .\scripts\build_outfit.py `
  --outfit-id <new-outfit-id> `
  --variant default `
  --master .\raw\master.png `
  --blink-sheet .\raw\blink_2x2.png `
  --reactions-sheet .\raw\reactions_2x2.png `
  --eyeroll-lead .\raw\eyeroll_lead.png `
  --eyeroll .\raw\eyeroll_full.png `
  --bg-key green `
  --register
```

运行全项 WCAG AA 对比度与资产体积校验：

```powershell
uv run --python 3.12 --with pillow .\scripts\verify_wcag.py
```
