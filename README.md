# March7thAssistant 低分辨率适配层

让 [March7thAssistant（三月七小助手）](https://github.com/moesnow/March7thAssistant) 在 **1366×768**（及其他 16:9 低分辨率）屏幕上正常执行任务。不修改游戏文件、不修改小助手源码、不注入游戏进程，只在小助手进程里做运行时补丁。

## 适配原理

小助手的图像素材、`assets/config/screens.json` 里的 crop 全都以 1920×1080 为基准。原版截图逻辑只在**真实宽度大于 1920** 时才把截图缩到 1920×1080；1366×768 时截图保持原尺寸，导致模板匹配和 OCR 全部找不到目标。

适配层做三件事：

| 补丁点 | 作用 |
| --- | --- |
| `Screenshot.take_screenshot` | 截图返回后放大到 1920×1080，并同步改写 `screenshot_pos` / `screenshot_scale_factor`，让后续点击坐标自动换算回真实屏幕 |
| `Automation.perform_ocr` | 同一帧截图只跑一次 OCR（原版每次找文本都会重复识别整张图），截图序号变化后自动失效 |
| `StarRailController.check_resolution` / `check_resolution_ratio` | 放行 1366×768 等 16:9 低分辨率，不再因“分辨率过低”直接抛错 |
| `utils.game_options.game_option_enabled` | 运行时关闭 `auto_set_resolution_enable`，避免小助手把窗口改成屏幕上放不下的 1920×1080 |
| `OCR.run` | 可选：把截图 JPEG 发到局域网设备做推理，电脑完全不加载本地 OCR 模型 |

点击坐标**无需单独补丁**：项目内部统一用 `pos / scale` 把识别帧坐标还原为屏幕坐标，只要截图侧参数正确，点击、拖动、OCR、归一化坐标都会自动对齐。

## 外挂推理算力（远程 OCR）

电脑内存不够跑 RapidOCR 时，可以把推理挪到手机/旧电脑/路由器上的 Linux 小机器。电脑只负责截图、编码 JPEG、发请求；服务端只负责推理并返回框和文字。

```bat
python launch.py --ocr-url http://192.168.1.23:8080/ocr --ocr-mode auto --entry app
```

| 参数 | 说明 |
| --- | --- |
| `--ocr-url` | 服务端地址；设置后才会启用远程推理 |
| `--ocr-mode auto` | 远程优先，失败自动回退本地（默认） |
| `--ocr-mode remote` | 只用远程，失败返回空结果，不加载本地模型 |
| `--ocr-mode local` | 不启用远程 |
| `--ocr-timeout` | 超时秒数，默认 15 |
| `--ocr-max-side` | 发送前把最长边缩到此像素，默认 0；缩小可降延迟和内存 |

也可用环境变量：`M7A_OCR_URL` / `M7A_OCR_MODE` / `M7A_OCR_TIMEOUT` / `M7A_OCR_MAX_SIDE` / `M7A_OCR_QUALITY` / `M7A_OCR_FALLBACK`。

服务端在 `phone_ocr_server.py`，返回格式与小助手内部一致：`[{box:[[x,y]×4], txt, score}, ...]`。如果发送前做了缩放，客户端会把返回的框按倍率放大回去，点击坐标不受影响。

## 安装与使用

1. 把本文件夹（`m7a-resolution-adapter`）整个复制到 March7thAssistant 根目录（与 `main.py`、`app.py` 同级）。
2. 游戏设置为 **1366×768**、16:9、**客户区**严格等于 1366×768。推荐全屏；如果用窗口模式，标题栏会吃掉高度，导致客户区变成 1366×728 之类，适配层会拒绝放行。
3. 关闭 HDR、帧率显示、微星小飞机/RTSS 等悬浮层；游戏内 UI 缩放保持 100%。Windows 显示缩放建议 100%（125% 会有 DPI 坐标误差）。
4. 双击 `启动适配层.bat` 打开图形界面；或直接命令行：

```bat
python launch.py --entry app
python launch.py --entry main -- full
```

> 需要 Python 3.12+（项目源码使用了 3.12 的 `type X = ...` 语法）。如果用官方打包版（exe）而不是源码版，本适配层不适用——exe 不走 Python 入口，需要改用源码运行。

### 手机端服务（Termux 示例）

建议用 F-Droid 版 Termux（Play 商店版太旧）。**一条命令安装并启动**：

```sh
curl -fsSL https://raw.githubusercontent.com/zjkl0330/m7a-resolution-adapter/main/termux-install.sh | bash
```

脚本会自动装依赖、装 RapidOCR（失败退 Tesseract）、在 `tmux` 会话 `m7a-ocr` 里启动服务，并打印电脑端应填的 IP 和命令。下面是手动步骤，便于排查：

```sh
pkg update && pkg upgrade -y
pkg install -y python git python-pillow python-numpy x11-repo
pkg update -y
pkg install -y opencv-python || pkg install -y opencv
git clone https://github.com/zjkl0330/m7a-resolution-adapter.git
cd m7a-resolution-adapter
```

`onnxruntime` 需要从 Termux 用户仓库装，之后装 RapidOCR：

```sh
pip install --extra-index-url https://termux-user-repository.github.io/pypi/ onnxruntime
pip install pyclipper shapely PyYAML six || true
pip install rapidocr
```

验证并启动服务：

```sh
rapidocrcheck
python phone_ocr_server.py --port 8080 --backend auto
```

如果 RapidOCR 装不上，`--backend auto` 会自动退到 Tesseract：

```sh
pkg install -y tesseract
mkdir -p $PREFIX/share/tessdata
curl -L -o $PREFIX/share/tessdata/chi_sim.traineddata \
  https://github.com/tesseract-ocr/tessdata_fast/raw/main/chi_sim.traineddata
python phone_ocr_server.py --port 8080 --backend tesseract
```

保持后台运行可用 `tmux`，或装 Termux:API 后 `termux-wake-lock` 防止息屏杀进程。手机端**不需要截图能力**，只需要收 JPEG。

## 验证

```bat
python adapter.py --selftest
python -m unittest discover -s m7a-resolution-adapter\tests -v
```

正常启动时日志会先出现：

```text
[m7a-adapter] 已安装：截图放大 + 同帧 OCR 缓存 + 分辨率放行 + 禁用自动改分辨率
[m7a-adapter] 放行窗口分辨率 1366x768（识别层放大到 1920x1080）
[m7a-adapter] 源窗口 1366x768 -> 识别帧 1920x1080，scale=1.405564，pos=(0, 0, 1920, 1080)
```

坐标自检已覆盖全屏、半区裁剪、`screens.json` 风格的小 crop，右边缘映射误差为 0 像素。

## 已知限制

- 只支持 **16:9** 低分辨率（1366×768、1280×720、1600×900 等）。非 16:9 窗口会被拒绝，避免误点击。
- 只作用于 `control_backend: local` 的本地客户端；云游戏、ADB、PlayCover 后端本身已有独立分辨率处理，不需要也不应启用本适配层。
- 放大截图会用 LANCZOS 插值，画面比原生 1080p 略糊；如果某些 OCR 阈值识别不稳，可在小助手配置里降低对应阈值。
- 1366×768 不是精确 16:9（1.7799 vs 1.7778），横纵缩放比相差约 0.05%，底部边缘误差小于 1 像素。
- 适配层针对 2026-12 的 master 分支（`Screenshot.take_screenshot`、`OCR.run`、`StarRailController.check_resolution`、`utils.game_options.game_option_enabled`）。小助手大版本重构后需要重新确认挂载点。
- 远程 OCR 的客户端链路已通过本地模拟服务测试（13/13），但**手机端 Termux/RapidOCR 未做真机验证**；首次部署请先用 `--ocr-mode auto` 保留本地回退。

## 排错

| 现象 | 检查 |
| --- | --- |
| 仍提示“游戏分辨率不正确” | 确认游戏客户区真的是 1366×768；确认 `cfg.game_title_name` 与实际窗口标题一致；确认是用 `launch.py` 启动而非直接双击原入口 |
| 识别得到但点击偏移 | 检查 Windows 显示缩放是否为 100%、是否有多显示器负坐标；确认没有手动改过 `ui_profile` |
| 完全找不到按钮 | 确认日志出现“识别帧 1920x1080”；若没有，说明补丁没挂上，检查是否为源码版且 Python 3.12+ |
| 窗口被自动改成 1920×1080 | 说明 `game_option_enabled` 补丁被绕过；同时在小助手配置里把 `auto_set_resolution_enable` 设为 `false` |
