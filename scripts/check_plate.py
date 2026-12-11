# scripts/check_plate.py
"""单图车牌识别自检（命令行）。

对照老师教程“步骤三：先跑通一张图的识别”的做法，本脚本直接调用项目的
``app01.utils.plate.recognize()``，把模型真正吐出来的东西打印清楚：

    - 识别到的车牌、置信度、置信等级（high / medium / low）
    - 车牌框坐标与占图比例、候选列表（多块车牌时）
    - 本次推理耗时、是否命中最小框宽过滤
    - 可选：把识别框画到图上另存，便于答辩演示

用法（在项目根目录，使用项目已有的解释器）：
    python scripts/check_plate.py                       # 默认用 models/sample.jpg
    python scripts/check_plate.py D:\\photos\\car.jpg     # 指定图片
    python scripts/check_plate.py car.jpg --save out.jpg # 画框另存
    python scripts/check_plate.py car.jpg --json        # 只输出 JSON，便于脚本消费

退出码：识别成功 0，识别失败 1，参数/环境错误 2。
"""

import argparse
import json
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "spms.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

from app01.utils.plate import confidence_level, load_error_message, model_ready, recognize  # noqa: E402

LEVEL_TEXT = {"high": "高（建议直接放行）", "medium": "中（可放行，注意核对）", "low": "低（建议人工确认）", "": "-"}


def draw_marked(image_path, result, out_path):
    """把识别框与置信度画到图上（文字只用 ASCII，避免 OpenCV 中文乱码）。

    注意：框坐标是“模型实际输入图”的坐标，所以这里用与 recognize() 相同的解码/缩放函数取图，
    否则大图缩放后画框会整体偏移。
    """
    import cv2

    from app01.utils.plate import _decode_image

    image = _decode_image(image_path.read_bytes())
    box = result.get("box")
    if box:
        x1, y1, x2, y2 = box
        cv2.rectangle(image, (x1, y1), (x2, y2), (0, 200, 0), 3)
        label = f"{result.get('confidence', 0):.2f} {result.get('level', '')}"
        cv2.putText(
            image,
            label,
            (x1, max(18, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 200, 0),
            2,
            cv2.LINE_AA,
        )
    cv2.imwrite(str(out_path), image)
    return out_path


def main():
    parser = argparse.ArgumentParser(description="单图车牌识别自检")
    parser.add_argument("image", nargs="?", default=str(BASE_DIR / "models" / "sample.jpg"), help="图片路径")
    parser.add_argument("--save", help="把识别框画到图上另存（如 plate_marked.jpg）")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出，便于脚本消费")
    args = parser.parse_args()

    image_path = Path(args.image)
    if not image_path.exists():
        print(f"[ERROR] 图片不存在：{image_path}")
        return 2

    if not model_ready():
        print(f"[ERROR] 识别模型不可用：{load_error_message() or '未知原因'}")
        return 2

    data = image_path.read_bytes()
    result = recognize(data)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("=" * 62)
        print(f"图片      : {image_path}")
        print(f"大小      : {len(data) / 1024:.1f} KB")
        print(f"阈值      : 需人工确认 < {settings.PLATE_CONFIDENCE_THRESHOLD:.2f}"
              f"（high ≥ {settings.PLATE_HIGH_CONFIDENCE:.2f}，low < {settings.PLATE_LOW_CONFIDENCE:.2f}）")
        print(f"最小框宽  : {settings.PLATE_MIN_BOX_WIDTH} px")
        print("-" * 62)
        if result["ok"]:
            print(f"识别车牌  : {result['plate']}")
            print(f"置信度    : {result['confidence']:.4f}  等级：{LEVEL_TEXT.get(result['level'], result['level'])}")
            print(f"车牌框    : {result['box']}  占图 {result['box_pct']}")
            print(f"耗时      : {result['elapsed_ms']} ms")
        else:
            print(f"识别结果  : 失败 —— {result['message']}")
            print(f"耗时      : {result['elapsed_ms']} ms")
        candidates = result.get("candidates") or []
        if len(candidates) > 1:
            print(f"候选列表  : 共 {len(candidates)} 块")
            for i, c in enumerate(candidates, 1):
                flag = "有效" if c.get("valid") else "格式存疑"
                print(f"  {i}. {c['plate']}  conf={c['confidence']:.4f}  level={c['level']}  {flag}  box={c['box']}")
        print("=" * 62)

    if args.save:
        out = draw_marked(image_path, result, args.save)
        print(f"已保存标注图：{out}")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
