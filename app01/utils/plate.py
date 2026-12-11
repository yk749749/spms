# app01/utils/plate.py
"""车牌识别封装（hyperlpr3 + ONNX Runtime，CPU 推理，不做模型训练）。

离线要点：
1. 权重已下载到 ``models/hyperlpr3/20230229/onnx``，调用时直接指定 folder；
2. hyperlpr3 导入时会按 ``HOMEPATH/.hyperlpr3`` 检查模型，缺失就联网下载。
   为了断网也能用，这里在 import 之前把 HOMEPATH 指到项目内的临时目录，
   并预建一个占位 ``20230229`` 目录，让它跳过下载逻辑；
3. 真正推理用的仍然是项目内的 ``models/hyperlpr3``，与占位目录无关。

识别结果结构（hyperlpr3 返回）：
    [plate_code, rec_confidence, plate_type, [x1, y1, x2, y2]]
"""

import logging
import os
import re
import threading
import time
from pathlib import Path

from django.conf import settings

logger = logging.getLogger("spms")

# 中国车牌（普通 7 位 / 新能源 8 位，含使、领、挂、学、警等结尾）
PROVINCES = "京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼使领"
PLATE_PATTERN = re.compile(
    rf"^[{PROVINCES}][A-HJ-NP-Z][A-HJ-NP-Z0-9]{{5,6}}([挂学警港澳])?$"
)

_MODEL_VERSION = "20230229"
_MODEL_DIR = Path(settings.PLATE_MODEL_DIR)
# hyperlpr3 的占位目录：只为了让 import 阶段不联网
_GUARD_HOME = Path(settings.BASE_DIR) / "models" / "_home"

_catcher = None
_catcher_lock = threading.Lock()
_load_error = None


def normalize_plate(text):
    """统一大写、去空格与点号，便于比对和入库。"""
    if not text:
        return ""
    return re.sub(r"[·\s.]", "", str(text)).upper()


def is_valid_plate(text):
    return bool(PLATE_PATTERN.match(normalize_plate(text)))


def confidence_level(confidence, manual=False):
    """置信度分级（参考老师教程的 high / medium / low 三档）。

    只影响界面提示用词，真正“要不要人工确认”仍由 settings.PLATE_CONFIDENCE_THRESHOLD 决定。
    """
    if manual:
        return "manual"
    value = float(confidence or 0)
    if value >= float(settings.PLATE_HIGH_CONFIDENCE):
        return "high"
    if value >= float(settings.PLATE_LOW_CONFIDENCE):
        return "medium"
    return "low"


def _prepare_guard_dir():
    """构造占位目录，避免 hyperlpr3 导入时下载模型。"""
    target = _GUARD_HOME / ".hyperlpr3" / _MODEL_VERSION
    target.mkdir(parents=True, exist_ok=True)


def _get_catcher():
    """懒加载识别器（单例 + 线程锁），首次调用约 1 秒，之后复用。"""
    global _catcher, _load_error
    if _catcher is not None:
        return _catcher
    with _catcher_lock:
        if _catcher is not None:
            return _catcher
        try:
            _prepare_guard_dir()
            os.environ["HOMEPATH"] = str(_GUARD_HOME)  # Windows 下 hyperlpr3 读的是 HOMEPATH
            os.environ.setdefault("HOME", str(_GUARD_HOME))

            import cv2  # noqa: F401
            import hyperlpr3 as lpr3

            _catcher = lpr3.LicensePlateCatcher(
                folder=str(_MODEL_DIR),
                detect_level=lpr3.DETECT_LEVEL_LOW,
            )
            logger.info("车牌识别模型加载完成：%s", _MODEL_DIR)
            _load_error = None
        except Exception as exc:  # noqa: BLE001
            _load_error = str(exc)
            logger.error("车牌识别模型加载失败：%s", exc)
            _catcher = None
        return _catcher


def model_ready():
    """模型是否可用（前端据此提示“可人工录入”）。"""
    return _get_catcher() is not None


def load_error_message():
    return _load_error or ""


def _decode_image(image_bytes, max_side=None):
    """字节流 → cv2 BGR 数组；超大图等比缩小以控制 CPU 推理耗时。"""
    import cv2
    import numpy as np

    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("图片无法解码，请确认是 JPG/PNG 格式")

    max_side = int(max_side or settings.PLATE_MAX_IMAGE_SIDE)
    h, w = image.shape[:2]
    if max(h, w) > max_side:
        scale = max_side / float(max(h, w))
        image = cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return image


def recognize(image_bytes):
    """识别单张抓拍图。

    返回：
        {
          "ok": bool, "plate": str, "confidence": float, "box": [x1,y1,x2,y2],
          "box_pct": [x%, y%, w%, h%], "elapsed_ms": int, "candidates": [...],
          "message": str
        }
    """
    catcher = _get_catcher()
    if catcher is None:
        return {
            "ok": False,
            "plate": "",
            "confidence": 0.0,
            "level": "",
            "box": None,
            "box_pct": None,
            "elapsed_ms": 0,
            "candidates": [],
            "message": "识别模型不可用，请人工录入车牌",
        }

    started = time.time()
    try:
        image = _decode_image(image_bytes)
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "plate": "",
            "confidence": 0.0,
            "level": "",
            "box": None,
            "box_pct": None,
            "elapsed_ms": 0,
            "candidates": [],
            "message": str(exc),
        }

    original = None
    try:
        results = catcher(image) or []
        # 缩小后再检测可能漏掉小车牌：失败时用原图再试一次（仅失败路径付出代价）
        if not results:
            original = _decode_image(image_bytes, max_side=10 ** 9)
            if original.shape[:2] != image.shape[:2]:
                results = catcher(original) or []
                if results:
                    image = original
    except Exception as exc:  # noqa: BLE001 - 推理异常不能冒到前端
        logger.error("车牌推理异常：%s", exc)
        return {
            "ok": False,
            "plate": "",
            "confidence": 0.0,
            "level": "",
            "box": None,
            "box_pct": None,
            "elapsed_ms": int((time.time() - started) * 1000),
            "candidates": [],
            "message": "识别过程出错，请重试或人工录入",
        }

    elapsed_ms = int((time.time() - started) * 1000)
    candidates = []
    height, width = image.shape[:2]
    for item in results:
        plate_code = normalize_plate(item[0])
        confidence = float(item[1])
        box = [int(v) for v in item[3]]
        candidates.append(
            {
                "plate": plate_code,
                "confidence": round(confidence, 4),
                "level": confidence_level(confidence),
                "box": box,
                "valid": is_valid_plate(plate_code),
                "_score": confidence,
                "_area": max(1, (box[2] - box[0]) * (box[3] - box[1])),
                "_w": max(0, box[2] - box[0]),
            }
        )

    if not candidates:
        return {
            "ok": False,
            "plate": "",
            "confidence": 0.0,
            "level": "",
            "box": None,
            "box_pct": None,
            "elapsed_ms": elapsed_ms,
            "candidates": [],
            "message": "未检测到车牌，请调整角度/光线后重拍",
        }

    # 过窄的框基本是误检（老师教程用 80px 门槛）；全被过滤时保留最大的那块，避免整张图白检
    min_width = int(getattr(settings, "PLATE_MIN_BOX_WIDTH", 0) or 0)
    usable = [c for c in candidates if c["_w"] >= min_width] or candidates

    # 综合置信度与车牌面积排序，优先选“又清楚又大”的那块
    usable.sort(key=lambda c: (c["_score"], c["_area"]), reverse=True)
    best = usable[0]
    box = best["box"]
    box_pct = [
        round(box[0] / width * 100, 2),
        round(box[1] / height * 100, 2),
        round((box[2] - box[0]) / width * 100, 2),
        round((box[3] - box[1]) / height * 100, 2),
    ]

    for c in candidates:
        c.pop("_score", None)
        c.pop("_area", None)
        c.pop("_w", None)

    return {
        "ok": bool(best["plate"]),
        "plate": best["plate"],
        "confidence": best["confidence"],
        "level": best["level"],
        "box": box,
        "box_pct": box_pct,
        "elapsed_ms": elapsed_ms,
        "candidates": candidates,
        "message": "识别成功",
    }
