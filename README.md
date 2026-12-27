# Gemini美化：伊蕾娜猫娘 Fumo 与悬浮桌宠

一套面向 **Antigravity / Gemini** 的毛绒 Fumo 质感**明暗双模式 2K 壁纸主题**与**独立 Windows 透明悬浮桌宠**。采用配置驱动换装架构与全项 WCAG AA 对比度配色，开箱即用。

![三套服装展示](docs/preview-outfits.png)

## 主要功能

- **明暗双模式 2K 毛毡壁纸主题（`魔女 Fumo 主题`）**
  - **浅色模式**：暖毛毡奶白主底色（`#FAF6F2`），搭配 2K 针织抱枕 Home 背景与四角轻柔云朵对话背景。
  - **暗色模式**：星夜深紫毛毡主底色（`#161224`），搭配实拍质感 2K 暗色针织抱枕 Home 背景与刺绣毛毡云朵对话背景。
  - 随系统深浅色自动无缝切换，正文、链接、按钮与代码语法高亮全部通过 **WCAG AA** 对比度校验。

![明暗双模式 2K 壁纸预览](docs/preview-wallpapers.png)

- **三套 Fumo 玩偶换装与随服装点缀色联动**
  - **经典魔女**：星芒胸针与深紫滚边旅人袍，支持「戴帽 / 摘帽」像素级对齐切换。
  - **异域舞娘**：青金薄纱与鎏金星纹舞裙，浅色点缀色自动微调为柔和青金色（无需帽子开关时自动锁定）。
  - **日常学院**：水手短袖与薰衣草格纹百褶短裙，浅色点缀色自动微调为浅薰衣草紫。

- **独立 Windows 透明悬浮桌宠（零进程注入）**
  - **像素级透明点击穿透**：仅玩偶本体与按钮响应点击，不遮挡日常编辑操作。
  - **生动动效与彩蛋互动**：支持 36 帧 `Smooth` 流畅眨眼与 12 帧手工定格感双预设；按住可静音平滑拖动，轻点触发 4 种随机刺绣表情（得意、鼓脸、害羞、开心）、台词气泡与柔和音效，快速连戳 4 次触发两段式「翻白眼」彩蛋。
  - **折叠式毛毡小衣橱**：下拉式服饰选择器、帽子开关联动、玩偶尺寸缩放滑块、纯净模式开关（隐藏背景壁纸保留当前配色）、套餐额度胶囊、静音开关、位置锁定、托盘隐藏、开机静默自启（打开 Antigravity 自动现身）与「仅 Antigravity 在前台时显示」。
  - **高性能异步架构**：后台优先级队列异步解码 WebP、全异步磁盘 I/O 与离屏光晕阴影缓存，日常运行与切换流畅不掉帧。

## 快速安装

### 方式一：下载 Release 压缩包（推荐）

1. 前往本仓库右侧 **Releases** 页面下载最新 `魔女Fumo主题与悬浮桌宠-v1.3.0-分享版.zip` 并完整解压。
2. 双击运行根目录的 `一键安装到Antigravity.bat`，插件将自动安装至：
   ```text
   %USERPROFILE%\.gemini\config\plugins\witch-fumo-theme
   ```
3. 打开 Antigravity，进入 **Settings > Appearance > Preset**（或在 Plugins 中打开「魔女 Fumo 互动主题」），选择 **魔女 Fumo 主题** 并点击 **Apply**。

### 方式二：克隆仓库安装

```powershell
git clone https://github.com/choco1ate-disc0/witch-fumo-theme.git
cd witch-fumo-theme
.\一键安装到Antigravity.bat
```

## 悬浮桌宠启动说明

- **首次启动**：双击安装目录内 `witch-fumo-theme\desktop-pet\启动魔女Fumo桌宠.bat`。
  - 未安装 `uv` 时脚本会自动引导一键安装；首次运行将自动拉取隔离的 Python 3.12 与 `PySide6` / `Pillow` 依赖（约 30–60 秒，不污染系统 Python 环境）。
- **日常使用**：首次启动成功后，之后直接双击 `启动魔女Fumo桌宠.vbs` 即可无黑框秒开（可右键发送到桌面快捷方式）。
- **仅使用壁纸主题**：若只需 Antigravity 明暗壁纸主题，安装后不启动桌宠即可，主题本体零外部依赖。

## 目录结构

```text
.
├── 一键安装到Antigravity.bat
├── 安装与使用说明.txt
├── docs/                           # README 预览图
└── witch-fumo-theme/               # Antigravity 插件本体
    ├── plugin.json                 # 插件清单
    ├── outfits.json                # 服装注册表与三套深浅配色定义
    ├── themes/                     # 明暗同名主题预设（witch-fumo-light/dark.json）
    ├── assets/
    │   ├── backgrounds/            # 明暗 2K 静态纯背景壁纸
    │   ├── outfits/                # 三套服装透明动效与表情 WebP 叠加层
    │   └── sounds/                 # 点击与连击交互音效 WAV
    ├── desktop-pet/                # Windows 独立透明悬浮桌宠（PySide6）
    └── scripts/                    # 新服装资产处理与 WCAG AA 校验脚本
```

## 声明

本项目为个人二创与 AI 辅助生成的 Fumo 风格美化主题及桌宠工具，仅供个人学习与交流使用，请勿用于商业用途。
