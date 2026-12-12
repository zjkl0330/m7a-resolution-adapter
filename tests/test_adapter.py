"""适配层自检：不依赖 Windows 或小助手依赖，直接 python -m unittest discover -s tests。"""

import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import adapter  # noqa: E402


class CoordinateTests(unittest.TestCase):
    def test_fullscreen_1366(self):
        frame = adapter.adapt_frame((0, 0, 1, 1), (0, 0, 1366, 768), 1.0)
        self.assertIsNotNone(frame)
        self.assertEqual(frame.image_size, (1920, 1080))
        self.assertEqual(frame.pos, (0, 0, 1920, 1080))
        self.assertAlmostEqual(frame.scale, 1920 / 1366, places=6)

    def test_roundtrip_fullscreen(self):
        frame = adapter.adapt_frame((0, 0, 1, 1), (0, 0, 1366, 768), 1.0)
        assert frame is not None
        for source_x, source_y in ((0, 0), (683, 384), (1365, 767)):
            frame_x = source_x * frame.image_size[0] / 1366
            frame_y = source_y * frame.image_size[1] / 768
            mapped = adapter.screen_point(frame, frame_x, frame_y)
            self.assertLessEqual(abs(mapped[0] - source_x), 1)
            self.assertLessEqual(abs(mapped[1] - source_y), 1)

    def test_crop_keeps_origin_and_scale(self):
        crop = (1264 / 1920, 286 / 1080, 546 / 1920, 746 / 1080)
        pos = (899.3, 203.4, 388.4, 530.7)
        frame = adapter.adapt_frame(crop, pos, 1.0)
        assert frame is not None
        self.assertEqual(frame.image_size, (546, 746))
        self.assertEqual(frame.pos[:2], (899, 203))
        self.assertAlmostEqual(frame.pos[2] / frame.scale, 388.4, places=1)

    def test_native_and_highdpi_untouched(self):
        self.assertIsNone(adapter.adapt_frame((0, 0, 1, 1), (0, 0, 1920, 1080), 1.0))
        self.assertIsNone(adapter.adapt_frame((0, 0, 1, 1), (0, 0, 1920, 1080), 0.75))

    def test_reject_non_16by9(self):
        self.assertIsNone(adapter.adapt_frame((0, 0, 1, 1), (0, 0, 1366, 700), 1.0))

    def test_resolution_rules(self):
        self.assertTrue(adapter.resolution_accepted((1366, 768)))
        self.assertTrue(adapter.resolution_accepted((1920, 1080)))
        self.assertFalse(adapter.resolution_accepted((800, 600)))
        self.assertFalse(adapter.resolution_accepted(None))


class PatchTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image

        self.screenshot_module = types.ModuleType("module.automation.screenshot")

        class FakeScreenshot:
            @staticmethod
            def take_screenshot(*args, **kwargs):
                return Image.new("RGB", (1366, 768)), (0, 0, 1366, 768), 1.0

        self.screenshot_module.Screenshot = FakeScreenshot

        self.automation_module = types.ModuleType("module.automation.automation")

        class FakeAutomation:
            ocr_calls = 0

            def __init__(self):
                self._screenshot_seq = 1
                self.screenshot = object()
                self.ocr_result = []

            def perform_ocr(self, *, raise_on_error=False):
                type(self).ocr_calls += 1
                self.ocr_result = [{"box": [[0, 0]], "txt": "测试", "score": 0.9}]

        self.automation_module.Automation = FakeAutomation

        self.ocr_module = types.ModuleType("module.ocr.ocr")

        class FakeOCR:
            ocr_calls = 0

            def __init__(self):
                self.logger = None
                self.ocr_time = 0.0
                self.ocr_count = 0

            def run(self, img, max_retries=3, *, recognition_only=False):
                type(self).ocr_calls += 1
                if getattr(type(self), "allow_local", False):
                    return ["本地"]
                raise AssertionError("远程 OCR 不应触发本地推理")

            def replace_strings(self, results):
                return results

            def _maybe_collect_garbage(self):
                pass

        self.ocr_module.OCR = FakeOCR

        self.controller_module = types.ModuleType("tasks.game.starrailcontroller")

        class FakeController:
            def get_resolution(self):
                return (1366, 768)

            def check_resolution(self, *args, **kwargs):
                raise AssertionError("不应走到原始分辨率校验")

            def check_resolution_ratio(self, *args, **kwargs):
                raise AssertionError("不应走到原始比例校验")

            def log_debug(self, message):
                pass

        self.controller_module.StarRailController = FakeController

        self.options_module = types.ModuleType("utils.game_options")

        def game_option_enabled(config, name):
            return True

        self.options_module.game_option_enabled = game_option_enabled

        self.saved = {}
        for name, module in (
            ("module", types.ModuleType("module")),
            ("module.automation", types.ModuleType("module.automation")),
            ("module.automation.screenshot", self.screenshot_module),
            ("module.automation.automation", self.automation_module),
            ("module.ocr", types.ModuleType("module.ocr")),
            ("module.ocr.ocr", self.ocr_module),
            ("tasks", types.ModuleType("tasks")),
            ("tasks.game", types.ModuleType("tasks.game")),
            ("tasks.game.starrailcontroller", self.controller_module),
            ("utils", types.ModuleType("utils")),
            ("utils.game_options", self.options_module),
        ):
            self.saved[name] = sys.modules.get(name)
            sys.modules[name] = module

        adapter.uninstall()
        adapter.install(verbose=False)

    def tearDown(self):
        adapter.uninstall()
        for name, module in self.saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    def test_screenshot_is_upscaled(self):
        image, pos, scale = self.screenshot_module.Screenshot.take_screenshot()
        self.assertEqual(image.size, (1920, 1080))
        self.assertEqual(pos, (0, 0, 1920, 1080))
        self.assertAlmostEqual(scale, 1920 / 1366, places=6)

    def test_resolution_gate_is_relaxed(self):
        self.assertIsNone(self.controller_module.StarRailController().check_resolution(1920, 1080))

    def test_ocr_cache_runs_once_per_frame(self):
        fake = self.automation_module.Automation()
        fake.perform_ocr()
        fake.perform_ocr()
        self.assertEqual(self.automation_module.Automation.ocr_calls, 1)
        fake._screenshot_seq = 2
        fake.perform_ocr()
        self.assertEqual(self.automation_module.Automation.ocr_calls, 2)

    def test_remote_ocr_avoids_local_inference(self):
        self.ocr_module.OCR.ocr_calls = 0
        os.environ["M7A_OCR_URL"] = "http://127.0.0.1:9/ocr"
        os.environ["M7A_OCR_MODE"] = "remote"
        try:
            adapter.uninstall()
            adapter.install(verbose=False)
            seen = {}

            def fake_post(config, payload, recognition_only=False):
                seen["payload"] = payload
                return [{"box": [[0, 0], [10, 0], [10, 10], [0, 10]], "txt": "远程", "score": 0.9}]

            with mock.patch.object(adapter, "post_ocr_image", side_effect=fake_post):
                ocr = self.ocr_module.OCR()
                result = ocr.run(Image.new("RGB", (20, 10)), 3)
            self.assertEqual(result[0]["txt"], "远程")
            self.assertTrue(seen["payload"].startswith(b"\xff\xd8"))
            self.assertEqual(self.ocr_module.OCR.ocr_calls, 0)
        finally:
            os.environ.pop("M7A_OCR_URL", None)
            os.environ.pop("M7A_OCR_MODE", None)

    def test_remote_ocr_scales_boxes_back(self):
        config = adapter.RemoteOCRConfig(max_side=100)
        image = __import__("PIL.Image", fromlist=["Image"]).new("RGB", (200, 50))
        payload, scale = adapter.encode_ocr_image(image, config)
        self.assertEqual(scale, 2.0)
        result = adapter.normalize_ocr_result(
            [{"box": [[0, 0], [10, 0], [10, 10], [0, 10]], "txt": "测试", "score": 0.8}], scale
        )
        self.assertEqual(result[0]["box"][2], [20.0, 20.0])

    def test_remote_fallback_to_local(self):
        os.environ["M7A_OCR_URL"] = "http://127.0.0.1:9/ocr"
        os.environ["M7A_OCR_MODE"] = "auto"
        self.ocr_module.OCR.allow_local = True
        self.ocr_module.OCR.ocr_calls = 0
        try:
            adapter.uninstall()
            adapter.install(verbose=False)
            with mock.patch.object(adapter, "post_ocr_image", side_effect=OSError("offline")):
                result = self.ocr_module.OCR().run(object(), 3)
            self.assertEqual(result, ["本地"])
            self.assertEqual(self.ocr_module.OCR.ocr_calls, 1)
        finally:
            self.ocr_module.OCR.allow_local = False
            os.environ.pop("M7A_OCR_URL", None)
            os.environ.pop("M7A_OCR_MODE", None)

    def test_auto_resolution_disabled(self):
        self.assertFalse(self.options_module.game_option_enabled(None, "auto_set_resolution_enable"))
        self.assertTrue(self.options_module.game_option_enabled(None, "auto_battle_detect_enable"))


if __name__ == "__main__":
    unittest.main()
