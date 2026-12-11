#!/usr/bin/env python
"""智慧停车管理系统（SPMS）命令行入口。

用法：
    python manage.py runserver 127.0.0.1:8000
"""
import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "spms.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "无法导入 Django，请确认已激活虚拟环境或安装 Django（pip install django）"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
