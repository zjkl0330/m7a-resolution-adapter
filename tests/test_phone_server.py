"""手机端 OCR 服务的 HTTP 协议自检（使用假后端，不需要真实模型）。"""

import io
import json
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import phone_ocr_server  # noqa: E402
import adapter  # noqa: E402


class PhoneServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        phone_ocr_server.OCRHandler.backend = (
            lambda image, recognition_only=False: [
                {"box": [[0, 0], [10, 0], [10, 10], [0, 10]], "txt": "联通成功", "score": 0.97}
            ]
        )
        phone_ocr_server.OCRHandler.max_side = 0
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), phone_ocr_server.OCRHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_health_and_ocr(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=5) as response:
            self.assertTrue(json.loads(response.read())["ok"])

        buffer = io.BytesIO()
        Image.new("RGB", (32, 16)).save(buffer, format="JPEG")
        config = adapter.RemoteOCRConfig(
            url=f"http://127.0.0.1:{self.port}/ocr", mode="remote"
        )
        result = adapter.remote_ocr(Image.open(io.BytesIO(buffer.getvalue())), config)
        self.assertEqual(result[0]["txt"], "联通成功")
        self.assertEqual(result[0]["box"][2], [10.0, 10.0])


if __name__ == "__main__":
    unittest.main()
