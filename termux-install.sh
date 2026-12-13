#!/usr/bin/env bash
# Termux 一键安装并启动远程 OCR 服务
# 用法：curl -fsSL https://raw.githubusercontent.com/zjkl0330/m7a-resolution-adapter/main/termux-install.sh | bash
set -euo pipefail

REPO_URL="https://github.com/zjkl0330/m7a-resolution-adapter.git"
REPO_DIR="${HOME}/m7a-resolution-adapter"
SESSION="m7a-ocr"
PORT="8080"

say() { printf '\n[m7a-ocr] %s\n' "$*"; }
die() { printf '\n[m7a-ocr] 错误：%s\n' "$*" >&2; exit 1; }

if [ -z "${PREFIX:-}" ] || [ ! -d "${PREFIX}" ]; then
    die "请在 Termux 里运行，不是普通 Linux 终端"
fi

say "更新 Termux 软件包"
pkg update -y
pkg upgrade -y

say "安装基础依赖"
pkg install -y python git curl tmux python-pillow python-numpy x11-repo
pkg update -y
pkg install -y opencv-python || pkg install -y opencv || true

say "获取适配层仓库"
if [ -d "${REPO_DIR}/.git" ]; then
    git -C "${REPO_DIR}" pull --ff-only || say "本地仓库有改动，跳过 git pull"
else
    git clone --depth 1 "${REPO_URL}" "${REPO_DIR}"
fi
cd "${REPO_DIR}"

say "安装 onnxruntime（Termux 用户仓库）"
python -m pip install --extra-index-url https://termux-user-repository.github.io/pypi/ onnxruntime
python -m pip install pyclipper shapely PyYAML six || true

BACKEND="auto"
say "安装 RapidOCR"
if python -m pip install rapidocr && rapidocrcheck >/dev/null 2>&1; then
    say "RapidOCR 可用"
else
    say "RapidOCR 不可用，改用 Tesseract 兜底"
    pkg install -y tesseract
    mkdir -p "${PREFIX}/share/tessdata"
    if [ ! -f "${PREFIX}/share/tessdata/chi_sim.traineddata" ]; then
        curl -fsSL -o "${PREFIX}/share/tessdata/chi_sim.traineddata" \
            https://github.com/tesseract-ocr/tessdata_fast/raw/main/chi_sim.traineddata
    fi
    BACKEND="tesseract"
fi

say "生成启动脚本"
cat > "${HOME}/start-m7a-ocr.sh" <<EOF
#!/usr/bin/env bash
set -euo pipefail
tmux has-session -t ${SESSION} 2>/dev/null && tmux kill-session -t ${SESSION}
tmux new-session -d -s ${SESSION} "cd ${REPO_DIR} && python phone_ocr_server.py --port ${PORT} --backend ${BACKEND}"
EOF
chmod +x "${HOME}/start-m7a-ocr.sh"

say "启动 OCR 服务"
"${HOME}/start-m7a-ocr.sh"

say "等待服务就绪"
READY=0
for _ in $(seq 1 20); do
    if curl -fsS "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
        READY=1
        break
    fi
    sleep 1
done
if [ "${READY}" -ne 1 ]; then
    say "服务未就绪，查看日志：tmux attach -t ${SESSION}"
    exit 1
fi

IP="$(ip -4 addr show wlan0 2>/dev/null | awk '/inet / {print $2}' | cut -d/ -f1 | head -n1)"
[ -z "${IP}" ] && IP="$(ip -4 addr 2>/dev/null | awk '/inet / {print $2}' | cut -d/ -f1 | grep -v '^127\.' | head -n1)"
[ -z "${IP}" ] && IP="手机IP"

say "安装完成"
printf '\n后端：%s\n手机地址：http://%s:%s/ocr\n' "${BACKEND}" "${IP}" "${PORT}"
printf '电脑端命令：\n  python launch.py --ocr-url http://%s:%s/ocr --ocr-mode auto --entry app\n' "${IP}" "${PORT}"
printf '\n常用命令：\n  tmux attach -t %s      # 查看服务日志\n  %s/start-m7a-ocr.sh    # 重启服务\n' "${SESSION}" "${HOME}"
