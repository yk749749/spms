# app01/utils/files.py
"""上传文件落盘工具：抓拍图 / 车辆照片统一按日期分目录保存。"""

import os
import uuid
from datetime import datetime

from django.core.files.storage import default_storage
from django.core.files.base import ContentFile


def save_capture(file_obj, prefix="capture"):
    """把上传的抓拍图存到 media/captures/日期/，返回相对路径（可直接给 ImageField）。

    :param file_obj: request.FILES 里的文件对象
    :param prefix: 文件名前缀，如 entry / exit
    """
    ext = os.path.splitext(getattr(file_obj, "name", "") or "")[1].lower() or ".jpg"
    if ext not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
        ext = ".jpg"
    today = datetime.now().strftime("%Y%m%d")
    name = f"captures/{today}/{prefix}_{uuid.uuid4().hex[:12]}{ext}"
    return default_storage.save(name, ContentFile(file_obj.read()))


def file_url(field_file):
    """ImageField → URL 字符串（没有图返回空串）。"""
    try:
        return field_file.url if field_file else ""
    except ValueError:
        return ""


def capture_url(path):
    """已保存的相对路径 → 可访问 URL（用于识别接口即时回显抓拍图）。"""
    if not path:
        return ""
    from django.conf import settings

    return settings.MEDIA_URL.rstrip("/") + "/" + str(path).replace("\\", "/").lstrip("/")
