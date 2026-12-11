# app01/utils/context_processors.py
"""模板全局上下文：站点名称、当前用户、待处理异常数等。"""

from app01 import models


def site_context(request):
    user = getattr(request, "user", None)
    pending = 0
    try:
        pending = models.Anomaly.objects.filter(status="unhandled").count()
    except Exception:  # 数据库尚未迁移时不能因为这里让页面 500
        pending = 0

    return {
        "SITE_NAME": "智慧停车管理系统",
        "current_user": user if user and user.is_authenticated else None,
        "pending_anomaly_count": pending,
    }
