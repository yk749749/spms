# app01/utils/captcha.py
"""图片验证码（登录页，需求 §1：可点击刷新）。

复用 ems 的生成思路：随机大写字母 + 干扰点 + 干扰线 + 边缘增强。
字体优先使用系统中文字体，找不到就退回 PIL 默认字体，保证任何机器都能出图。
"""

import random
from io import BytesIO
from pathlib import Path

from django.http import HttpResponse
from PIL import Image, ImageDraw, ImageFilter, ImageFont

WIDTH, HEIGHT, CHAR_LENGTH, FONT_SIZE = 120, 36, 4, 28

_FONT_CANDIDATES = [
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("C:/Windows/Fonts/segoeui.ttf"),
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]


def _load_font(size):
    for path in _FONT_CANDIDATES:
        try:
            if path.exists():
                return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    return ImageFont.load_default()


def random_code(width=WIDTH, height=HEIGHT, char_length=CHAR_LENGTH):
    """生成验证码图片与字符串。"""
    code_chars = []
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = _load_font(FONT_SIZE)

    def rnd_color():
        return (random.randint(0, 160), random.randint(20, 140), random.randint(60, 200))

    for i in range(char_length):
        char = chr(random.randint(65, 90))
        code_chars.append(char)
        draw.text(
            (6 + i * (width - 12) / char_length, random.randint(0, 4)),
            char,
            font=font,
            fill=rnd_color(),
        )

    # 干扰点
    for _ in range(120):
        draw.point((random.randint(0, width), random.randint(0, height)), fill=rnd_color())

    # 干扰线
    for _ in range(6):
        x1, y1 = random.randint(0, width), random.randint(0, height)
        x2, y2 = random.randint(0, width), random.randint(0, height)
        draw.line((x1, y1, x2, y2), fill=rnd_color(), width=1)

    # 干扰弧线
    for _ in range(20):
        x, y = random.randint(0, width), random.randint(0, height)
        draw.arc((x, y, x + 8, y + 6), 0, random.randint(90, 360), fill=rnd_color())

    img = img.filter(ImageFilter.EDGE_ENHANCE_MORE)
    return img, "".join(code_chars)


def captcha_response(request, session_key="image_code"):
    """生成验证码并写入 session，返回 PNG 响应（禁用缓存）。"""
    img, code = random_code()
    request.session[session_key] = code

    stream = BytesIO()
    img.save(stream, format="PNG")
    response = HttpResponse(stream.getvalue(), content_type="image/png")
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response["Pragma"] = "no-cache"
    return response
