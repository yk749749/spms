# app01/views/anomaly.py
"""异常台账（需求 §9）。

- 类型：无入场记录 / 重复入场 / 超时未出场 / 识别低置信 / 车位已满；
- 可按类型、状态筛选；
- 标记处理时记录处理人、处理时间与备注。
"""

import logging

from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone

from app01 import models
from app01.utils.ajax import ajax_view, fail, ok
from app01.utils.pagination import Pagination

logger = logging.getLogger("spms")


def _queryset(request):
    qs = models.Anomaly.objects.select_related("record", "handled_by").order_by("-create_time", "-id")
    keyword = request.GET.get("q", "").strip()
    if keyword:
        qs = qs.filter(Q(plate_no__icontains=keyword) | Q(description__icontains=keyword))
    a_type = request.GET.get("type", "").strip()
    if a_type:
        qs = qs.filter(anomaly_type=a_type)
    status = request.GET.get("status", "").strip()
    if status:
        qs = qs.filter(status=status)
    return qs, {"keyword": keyword, "type": a_type, "status": status}


def _context(request):
    qs, filters = _queryset(request)
    page_object = Pagination(request, qs, page_size=10)
    counts = {
        "total": qs.count(),
        "unhandled": qs.filter(status="unhandled").count(),
        "by_type": {row["anomaly_type"]: row["count"] for row in qs.values("anomaly_type").annotate(count=Count("id"))},
    }
    return {
        "queryset": page_object.page_queryset,
        "page_string": page_object.html(always_show=True),
        "total_count": page_object.total_count,
        "filters": filters,
        "type_choices": models.Anomaly.TYPE_CHOICES,
        "status_choices": models.Anomaly.STATUS_CHOICES,
        "counts": counts,
    }


def anomaly_list(request):
    return render(request, "anomaly/list.html", _context(request))


@ajax_view
def anomaly_fragment(request):
    ctx = _context(request)
    rows = render(request, "anomaly/_rows.html", ctx).content.decode("utf-8")
    return ok({"rows": rows, "pagination": ctx["page_string"], "total": ctx["total_count"]})


@ajax_view
def anomaly_handle(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")
    aid = request.POST.get("id")
    note = request.POST.get("note", "").strip()
    anomaly = models.Anomaly.objects.filter(id=aid).first()
    if not anomaly:
        return fail("异常记录不存在")
    if anomaly.status == "handled":
        return fail("该异常已处理")

    anomaly.status = "handled"
    anomaly.handled_by = request.user
    anomaly.handled_at = timezone.now()
    anomaly.handle_note = note[:200]
    anomaly.save()
    logger.info("异常处理 id=%s by=%s", aid, request.user.username)
    return ok({"message": "已标记为处理完成"})
