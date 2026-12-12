"""March7thAssistant 分辨率适配层（1366x768 -> 1920x1080）。

原理
----
三月七小助手的识别素材与 screens.json 中的 crop 都是 1920x1080 基准。
原版只在「真实宽度 > 1920」时把截图缩到 1920x1080；1366x768 时截图保持原尺寸，
模板匹配和 OCR 因此全部失效。本适配层在截图返回后把它放大到 1920x1080，并同步
修正 screenshot_pos / screenshot_scale_factor，使后续的坐标换算自动落在真实屏幕上。

它同时放行 1366x768 这类 16:9 低分辨率窗口的分辨率校验，并禁用自动改分辨率，
避免小助手试图把窗口改成屏幕上放不下的 1920x1080。

用法
----
    python adapter.py --entry app          # 启动图形界面
    python adapter.py --entry main -- full # 直接跑任务
    python adapter.py --selftest           # 只跑坐标换算自检，不需要 Windows/依赖

把本文件放到 March7thAssistant 根目录后，也可双击 启动适配层.bat。
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

TARGET_SIZE = (1920, 1080)
DEFAULT_ALLOWED = ((1366, 768), (1280, 720), (1600, 900), (1360, 768))
_MIN_SOURCE = (960, 540)
_ASPECT_TOLERANCE = 0.02  # 1366x768 = 1.7799，1920x1080 = 1.7778


@dataclass(frozen=True)
class AdaptedFrame:
    image_size: tuple[int, int]
    pos: tuple[int, int, int, int]
    scale: float
    source_capture_size: tuple[int, int]
    full_source_size: tuple[int, int]

    def describe(self) -> str:
        return (
            f"源窗口 {self.full_source_size[0]}x{self.full_source_size[1]} -> "
            f"识别帧 {self.image_size[0]}x{self.image_size[1]}，"
            f"scale={self.scale:.6f}，pos={self.pos}"
        )


def _crop_tuple(crop: Sequence[float]) -> tuple[float, float, float, float]:
    if crop is None or len(crop) != 4:
        return (0.0, 0.0, 1.0, 1.0)
    return tuple(float(v) for v in crop)  # type: ignore[return-value]


def is_target_size(size: tuple[int, int], target: tuple[int, int] = TARGET_SIZE) -> bool:
    return abs(size[0] - target[0]) <= 2 and abs(size[1] - target[1]) <= 2


def adapt_frame(
    crop: Sequence[float],
    pos: Sequence[float],
    scale: float,
    target: tuple[int, int] = TARGET_SIZE,
) -> AdaptedFrame | None:
    """计算放大后的截图尺寸与坐标换算参数。

    pos / scale 是原版 take_screenshot 的返回值：
      pos = (截图区域左上角屏幕坐标 x, y, 缩放后宽, 缩放后高)
      scale = 识别帧像素 / 真实屏幕像素

    返回 None 表示不需要适配（原生 1920x1080 或原版已处理的高分屏）。
    """
    left, top, scaled_w, scaled_h = (float(v) for v in pos[:4])
    if scale <= 0 or scaled_w <= 0 or scaled_h <= 0:
        return None

    crop_left, crop_top, crop_w, crop_h = _crop_tuple(crop)
    if crop_w <= 0 or crop_h <= 0:
        return None

    # 反推真实屏幕上的截图区域与完整窗口尺寸。
    capture_w = scaled_w / scale
    capture_h = scaled_h / scale
    full_w = capture_w / crop_w
    full_h = capture_h / crop_h
    if full_w <= 0 or full_h <= 0:
        return None

    if is_target_size((full_w, full_h), target):
        return None

    target_aspect = target[0] / target[1]
    if abs(full_w / full_h - target_aspect) / target_aspect > _ASPECT_TOLERANCE:
        return None
    if full_w >= target[0] or full_h >= target[1]:
        # 大于目标的分辨率由原版自身缩放逻辑处理，不重复适配。
        return None
    if full_w < _MIN_SOURCE[0] or full_h < _MIN_SOURCE[1]:
        return None

    image_w = max(1, round(target[0] * crop_w))
    image_h = max(1, round(target[1] * crop_h))
    # scale 必须让 pos[2] / scale 还原成真实屏幕宽度，保证点击坐标不偏移。
    new_scale = image_w / capture_w
    new_pos = (int(round(left)), int(round(top)), image_w, image_h)
    return AdaptedFrame(
        image_size=(image_w, image_h),
        pos=new_pos,
        scale=new_scale,
        source_capture_size=(int(round(capture_w)), int(round(capture_h))),
        full_source_size=(int(round(full_w)), int(round(full_h))),
    )


def screen_point(frame: AdaptedFrame, x: float, y: float) -> tuple[int, int]:
    """把 1920x1080 识别帧中的点换算为真实屏幕坐标，用于自检。"""
    return (int(x / frame.scale) + frame.pos[0], int(y / frame.scale) + frame.pos[1])


_STATE: dict[str, object] = {}


def resolution_accepted(
    resolution: Sequence[int] | None,
    target: tuple[int, int] = TARGET_SIZE,
    allowed: Sequence[tuple[int, int]] = DEFAULT_ALLOWED,
) -> bool:
    """判断某个窗口分辨率是否可以放行分辨率校验。"""
    if not resolution or len(resolution) < 2:
        return False
    width, height = int(resolution[0]), int(resolution[1])
    if (width, height) == target:
        return True
    if (width, height) in tuple(tuple(v) for v in allowed):
        return True
    if width < _MIN_SOURCE[0] or height < _MIN_SOURCE[1]:
        return False
    if width >= target[0] or height >= target[1]:
        return False
    target_aspect = target[0] / target[1]
    return abs(width / height - target_aspect) / target_aspect <= _ASPECT_TOLERANCE


def install(target: tuple[int, int] = TARGET_SIZE, verbose: bool = True) -> None:
    """给当前进程打补丁；必须在 app.py / main.py 被执行前调用。"""
    if _STATE.get("installed"):
        return

    from module.automation.screenshot import Screenshot

    original_take = Screenshot.take_screenshot
    original_check = None
    original_ratio = None
    original_option = None

    def patched_take(*args, **kwargs):
        result = original_take(*args, **kwargs)
        if not isinstance(result, tuple) or len(result) != 3:
            return result
        image, pos, scale = result
        if image is None:
            return result
        crop = args[1] if len(args) > 1 else kwargs.get("crop", (0, 0, 1, 1))
        adapted = adapt_frame(crop, pos, scale, target)
        if adapted is None:
            return result
        try:
            from PIL import Image

            resample = getattr(Image, "Resampling", Image).LANCZOS
            resized = image.resize(adapted.image_size, resample)
        except Exception as error:  # 截图异常时保持原行为，不拖垮任务
            if verbose:
                print(f"[m7a-adapter] 放大截图失败，沿用原截图：{error}", file=sys.stderr)
            return result
        if verbose and not _STATE.get("reported"):
            print(f"[m7a-adapter] {adapted.describe()}", file=sys.stderr)
            _STATE["reported"] = True
        return resized, adapted.pos, adapted.scale

    Screenshot.take_screenshot = staticmethod(patched_take)
    _STATE["take_screenshot"] = original_take

    # 同一帧截图只跑一次 OCR：原版每次 find_text_element 都会重复识别整张图。
    try:
        from module.automation.automation import Automation

        original_perform = Automation.perform_ocr

        def patched_perform(self, *, raise_on_error=False):
            key = (getattr(self, "_screenshot_seq", None), id(getattr(self, "screenshot", None)))
            if getattr(self, "_adapter_ocr_key", None) == key and hasattr(self, "_adapter_ocr_result"):
                self.ocr_result = self._adapter_ocr_result
                return None
            original_perform(self, raise_on_error=raise_on_error)
            self._adapter_ocr_key = key
            self._adapter_ocr_result = getattr(self, "ocr_result", [])
            return None

        Automation.perform_ocr = patched_perform
        _STATE["perform_ocr"] = original_perform
    except Exception as error:
        if verbose:
            print(f"[m7a-adapter] OCR 缓存补丁跳过：{error}", file=sys.stderr)

    # 分辨率门槛：放行 1366x768 等 16:9 低分辨率，避免任务启动时直接抛错。
    try:
        from tasks.game.starrailcontroller import StarRailController

        original_check = StarRailController.check_resolution

        def patched_check(self, target_width, target_height, *, auto_resize=False):
            try:
                current = self.get_resolution()
            except Exception:
                current = None
            if resolution_accepted(current, (target_width, target_height)):
                if verbose and not _STATE.get("resolution_reported"):
                    print(
                        f"[m7a-adapter] 放行窗口分辨率 {current[0]}x{current[1]}"
                        f"（识别层放大到 {target_width}x{target_height}）",
                        file=sys.stderr,
                    )
                    _STATE["resolution_reported"] = True
                return None
            return original_check(self, target_width, target_height, auto_resize=False)

        StarRailController.check_resolution = patched_check
        _STATE["check_resolution"] = original_check

        original_ratio = StarRailController.check_resolution_ratio

        def patched_ratio(self, target_width, target_height):
            try:
                current = self.get_resolution()
            except Exception:
                current = None
            if resolution_accepted(current, (target_width, target_height)):
                return None
            return original_ratio(self, target_width, target_height)

        StarRailController.check_resolution_ratio = patched_ratio
        _STATE["check_resolution_ratio"] = original_ratio
    except Exception as error:
        if verbose:
            print(f"[m7a-adapter] 分辨率校验补丁跳过：{error}", file=sys.stderr)

    # 禁止自动改分辨率：1366x768 屏幕放不下 1920x1080 窗口。
    try:
        import utils.game_options as game_options

        original_option = game_options.game_option_enabled

        def patched_option(config, name):
            if name == "auto_set_resolution_enable":
                return False
            return original_option(config, name)

        game_options.game_option_enabled = patched_option
        for module in list(sys.modules.values()):
            if getattr(module, "game_option_enabled", None) is original_option:
                module.game_option_enabled = patched_option
        _STATE["game_option_enabled"] = original_option
    except Exception as error:
        if verbose:
            print(f"[m7a-adapter] 自动分辨率补丁跳过：{error}", file=sys.stderr)

    _STATE["installed"] = True
    if verbose:
        print("[m7a-adapter] 已安装：截图放大 + 同帧 OCR 缓存 + 分辨率放行 + 禁用自动改分辨率", file=sys.stderr)


def uninstall() -> None:
    """恢复补丁，供测试使用。"""
    if not _STATE.get("installed"):
        return
    try:
        from module.automation.screenshot import Screenshot

        Screenshot.take_screenshot = _STATE["take_screenshot"]
    except Exception:
        pass
    try:
        from module.automation.automation import Automation

        if _STATE.get("perform_ocr"):
            Automation.perform_ocr = _STATE["perform_ocr"]
    except Exception:
        pass
    try:
        from tasks.game.starrailcontroller import StarRailController

        if _STATE.get("check_resolution"):
            StarRailController.check_resolution = _STATE["check_resolution"]
        if _STATE.get("check_resolution_ratio"):
            StarRailController.check_resolution_ratio = _STATE["check_resolution_ratio"]
    except Exception:
        pass
    if _STATE.get("game_option_enabled"):
        try:
            import utils.game_options as game_options

            game_options.game_option_enabled = _STATE["game_option_enabled"]
        except Exception:
            pass
    _STATE.clear()


def selftest() -> int:
    """不依赖小助手运行环境，验证坐标换算是否闭环。"""
    cases = [
        ("1366x768 全屏", (0, 0, 1, 1), (0, 0, 1366, 768), 1.0),
        ("1366x768 半区", (0.5, 0, 0.5, 1), (683, 0, 683, 768), 1.0),
        ("1366x768 小窗 crop", (1264 / 1920, 286 / 1080, 546 / 1920, 746 / 1080),
         (899, 203, 389, 531), 1.0),
    ]
    ok = True
    for name, crop, pos, scale in cases:
        frame = adapt_frame(crop, pos, scale)
        if frame is None:
            print(f"FAIL {name}: 未生成适配参数")
            ok = False
            continue
        # 识别帧右边缘映射回屏幕，必须等于截图区域右边缘。
        mapped_right = screen_point(frame, frame.image_size[0], frame.image_size[1])
        expected_right = (int(pos[0] + pos[2]), int(pos[1] + pos[3]))
        # screen_point 会截断小数，允许 1 像素误差。
        good = all(abs(a - b) <= 1 for a, b in zip(mapped_right, expected_right))
        print(f"{'PASS' if good else 'FAIL'} {name}: {frame.describe()}；右边缘 {mapped_right} vs {expected_right}")
        ok = ok and good

    for name, crop, pos, scale in [
        ("原生 1920x1080", (0, 0, 1, 1), (0, 0, 1920, 1080), 1.0),
        ("高分屏 2560x1440（原版已缩放）", (0, 0, 1, 1), (0, 0, 1920, 1080), 0.75),
        ("非 16:9", (0, 0, 1, 1), (0, 0, 1366, 700), 1.0),
    ]:
        untouched = adapt_frame(crop, pos, scale) is None
        print(f"{'PASS' if untouched else 'FAIL'} {name}: 应保持原样")
        ok = ok and untouched

    accepted = resolution_accepted((1366, 768)) and not resolution_accepted((800, 600))
    print(f"{'PASS' if accepted else 'FAIL'} 分辨率放行规则")
    return 0 if ok else 1


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="March7thAssistant 分辨率适配层自检")
    parser.add_argument("--selftest", action="store_true", help="只运行坐标换算自检")
    args = parser.parse_args(argv)
    return selftest()


if __name__ == "__main__":
    raise SystemExit(_main())
