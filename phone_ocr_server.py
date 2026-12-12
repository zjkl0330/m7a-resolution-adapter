"""手机端 OCR 推理服务（Termux / Android 可跑）。

电脑只把截图 JPEG POST 过来，本服务返回与 March7thAssistant 兼容的 JSON：
    [{"box": [[x1,y1],[x2,y2],[x3,y3],[x4,y4]], "txt": "文字", "score": 0.95}, ...]

后端：
  rapidocr  - 推荐，和三月七小助手同引擎；Termux 需安装 rapidocr + onnxruntime
  tesseract - 兜底，pkg install tesseract 并放好 chi_sim.traineddata

启动：
    python phone_ocr_server.py --port 8080 --backend auto
电脑端：
    python launch.py --ocr-url http://手机IP:8080/ocr --ocr-mode auto --entry app
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
    from PIL import Image
except ImportError:
    sys.exit("缺少 Pillow：pkg install python-pillow 或 pip install pillow")


class RapidOCRBackend:
    name = "rapidocr"

    def __init__(self):
        engine_cls = None
        try:
            from rapidocr_onnxruntime import RapidOCR as Engine

            engine_cls = Engine
        except ImportError:
            try:
                from rapidocr import RapidOCR as Engine

                engine_cls = Engine
            except ImportError as error:
                raise RuntimeError(
                    "未找到 rapidocr / rapidocr_onnxruntime，请先安装；或用 --backend tesseract"
                ) from error
        self.engine = engine_cls()

    def __call__(self, image, recognition_only=False):
        import numpy as np

        pixels = np.asarray(image.convert("RGB"))
        result = self.engine(pixels)
        if isinstance(result, tuple):
            result = result[0]
        output = []
        for item in result or []:
            if len(item) < 3:
                continue
            box, text, score = item[0], item[1], item[2]
            points = [[float(p[0]), float(p[1])] for p in box[:4]]
            output.append({"box": points, "txt": str(text), "score": float(score)})
        return output


class TesseractBackend:
    name = "tesseract"

    def __init__(self, language="chi_sim+eng"):
        self.language = language
        try:
            subprocess.run(
                ["tesseract", "--version"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
        except Exception as error:
            raise RuntimeError("未找到 tesseract：pkg install tesseract") from error

    def __call__(self, image, recognition_only=False):
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        process = subprocess.run(
            ["tesseract", "stdin", "stdout", "tsv", "-l", self.language],
            input=buffer.getvalue(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        output = []
        reader = csv.DictReader(io.StringIO(process.stdout.decode("utf-8", "ignore")), delimiter="\t")
        for row in reader:
            text = (row.get("text") or "").strip()
            if not text:
                continue
            try:
                confidence = float(row.get("conf", 0))
            except (TypeError, ValueError):
                confidence = 0.0
            if confidence < 0:
                continue
            try:
                left = float(row["left"])
                top = float(row["top"])
                width = float(row["width"])
                height = float(row["height"])
            except (KeyError, TypeError, ValueError):
                continue
            output.append(
                {
                    "box": [
                        [left, top],
                        [left + width, top],
                        [left + width, top + height],
                        [left, top + height],
                    ],
                    "txt": text,
                    "score": confidence / 100.0,
                }
            )
        return output


def build_backend(name: str, max_side: int = 0):
    if name == "auto":
        try:
            return RapidOCRBackend()
        except Exception as error:
            print(f"[ocr-server] RapidOCR 不可用（{error}），改用 Tesseract", file=sys.stderr)
            return TesseractBackend()
    if name == "rapidocr":
        return RapidOCRBackend()
    if name == "tesseract":
        return TesseractBackend()
    raise ValueError(f"未知后端：{name}")


class OCRHandler(BaseHTTPRequestHandler):
    backend = None
    max_side = 0

    def log_message(self, fmt, *args):
        sys.stderr.write("[ocr-server] " + (fmt % args) + "\n")

    def _send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if urlparse(self.path).path in ("/", "/health"):
            self._send_json({"ok": True, "backend": getattr(type(self).backend, "name", "none")})
        else:
            self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        if urlparse(self.path).path != "/ocr":
            self._send_json({"error": "not found"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length < 40 * 1024 * 1024:
                raise ValueError("图片大小异常")
            payload = self.rfile.read(length)
            image = Image.open(io.BytesIO(payload)).convert("RGB")
            if self.max_side > 0 and max(image.size) > self.max_side:
                ratio = self.max_side / max(image.size)
                image = image.resize(
                    (max(1, int(image.width * ratio)), max(1, int(image.height * ratio)))
                )
            recognition_only = "recognition_only=1" in self.path
            results = type(self).backend(image, recognition_only)
            self._send_json(results)
        except Exception as error:
            self._send_json({"error": str(error)}, 500)


def main() -> int:
    parser = argparse.ArgumentParser(description="手机端局域网 OCR 推理服务")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--backend", default="auto", choices=("auto", "rapidocr", "tesseract"))
    parser.add_argument("--max-side", type=int, default=0, help="服务端再缩小一层，0 表示不缩")
    args = parser.parse_args()

    OCRHandler.backend = build_backend(args.backend, args.max_side)
    OCRHandler.max_side = args.max_side
    server = ThreadingHTTPServer((args.host, args.port), OCRHandler)
    print(
        f"[ocr-server] 后端={OCRHandler.backend.name} 监听 http://{args.host}:{args.port}/ocr",
        file=sys.stderr,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
