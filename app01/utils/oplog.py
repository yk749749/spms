# app01/utils/oplog.py
"""操作日志：补录、作废、导入、配置变更等关键动作统一留痕（扩展功能 6）。"""

from app01 import models


def log_action(request, action, target="", detail="", operator=None):
    """写一条 OperationLog。

    :param request: 用于取当前用户与 IP
    :param action: 动作名，如「补录」「作废」「导入月卡」
    :param target: 操作对象，如车牌号 / 记录 ID
    :param detail: 明细描述
    """
    user = operator or getattr(request, "user", None)
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None

    ip = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get(
        "REMOTE_ADDR"
    )
    models.OperationLog.objects.create(
        operator=user if user else None,
        username=getattr(user, "username", "") or "",
        action=action,
        target=str(target or "")[:120],
        detail=str(detail or "")[:300],
        ip=ip or None,
    )
