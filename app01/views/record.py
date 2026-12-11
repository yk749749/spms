# app01/views/record.py
"""停车记录与台账（需求 §7）。

- 按车牌 / 状态 / 日期区间筛选 + 分页（翻页保留条件）；
- 记录关联车辆档案与操作员；
- 导出 Excel 走当前筛选条件；
- 批量作废（扩展）留操作日志。
"""

import logging
from datetime import datetime, timedelta

from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone

from app01 import models
from app01.utils.ajax import ajax_view, fail, ok
from app01.utils.decorators import admin_required
from app01.utils.excel import records_to_excel
from app01.utils.files import file_url
from app01.utils.oplog import log_action
from app01.utils.owners import OwnerError, save_owner
from app01.utils.pagination import Pagination

logger = logging.getLogger("spms")


def _parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value.replace("/", "-"), "%Y-%m-%d").date()
    except ValueError:
        return None


def _queryset(request):
    qs = models.ParkingRecord.objects.select_related(
        "vehicle", "operator", "entry_operator", "space", "monthly_card"
    ).order_by("-entry_time", "-id")

    keyword = request.GET.get("q", "").strip()
    if keyword:
        qs = qs.filter(Q(plate_no__icontains=keyword) | Q(vehicle__owner__icontains=keyword))

    status = request.GET.get("status", "").strip()
    if status:
        qs = qs.filter(status=status)

    start = _parse_date(request.GET.get("start"))
    end = _parse_date(request.GET.get("end"))
    # 用“本地零点 → 次日零点”的区间代替 entry_time__date：
    # MySQL 未加载时区表时 __date 会经 CONVERT_TZ 变成 NULL，导致筛选永远为空。
    if start:
        qs = qs.filter(entry_time__gte=timezone.make_aware(datetime.combine(start, datetime.min.time())))
    if end:
        next_day = end + timedelta(days=1)
        qs = qs.filter(entry_time__lt=timezone.make_aware(datetime.combine(next_day, datetime.min.time())))

    return qs, {"keyword": keyword, "status": status,
                "start": request.GET.get("start", ""), "end": request.GET.get("end", "")}


def _context(request):
    qs, filters = _queryset(request)
    page_object = Pagination(request, qs, page_size=10)
    status_counts = {row["status"]: row["count"] for row in qs.values("status").annotate(count=Count("id"))}
    return {
        "queryset": page_object.page_queryset,
        "page_string": page_object.html(always_show=True),
        "total_count": page_object.total_count,
        "filters": filters,
        "status_choices": models.ParkingRecord.STATUS_CHOICES,
        "status_counts": status_counts,
    }


def record_list(request):
    return render(request, "record/list.html", _context(request))


@ajax_view
def record_fragment(request):
    ctx = _context(request)
    rows = render(request, "record/_rows.html", ctx).content.decode("utf-8")
    return ok({"rows": rows, "pagination": ctx["page_string"], "total": ctx["total_count"]})


@ajax_view
def record_detail(request):
    rid = request.GET.get("id")
    record = models.ParkingRecord.objects.select_related("vehicle", "operator", "entry_operator", "space").filter(id=rid).first()
    if not record:
        return fail("记录不存在")

    anomalies = [
        {
            "type": item.get_anomaly_type_display(),
            "description": item.description,
            "status": item.get_status_display(),
            "time": timezone.localtime(item.create_time).strftime("%Y-%m-%d %H:%M"),
        }
        for item in record.anomalies.all()
    ]

    return ok(
        {
            "id": record.id,
            "plate_no": record.plate_no,
            "owner": record.vehicle.owner if record.vehicle else "",
            "phone": record.vehicle.phone if record.vehicle else "",
            "entry_time": timezone.localtime(record.entry_time).strftime("%Y-%m-%d %H:%M"),
            "exit_time": timezone.localtime(record.exit_time).strftime("%Y-%m-%d %H:%M") if record.exit_time else "仍在场",
            "duration_text": record.duration_text,
            "amount": float(record.amount or 0),
            "billing_detail": record.billing_detail or "暂无计费明细",
            "status_text": record.get_status_display(),
            "source_text": record.get_source_display(),
            "space": str(record.space) if record.space else "",
            "entry_operator": record.entry_operator.display_name if record.entry_operator else "",
            "operator": record.operator.display_name if record.operator else "",
            "entry_image": file_url(record.entry_image),
            "exit_image": file_url(record.exit_image),
            "entry_confidence": record.entry_confidence,
            "exit_confidence": record.exit_confidence,
            "anomalies": anomalies,
        }
    )


@ajax_view
def record_owner(request):
    """补填车主姓名（识别入场只有车牌、没有档案时用）。

    台账「车主」列、入场成功面板、月卡表单都会调这里；
    不限定管理员——收费岗现场问到车主姓名就该能录。
    """
    if request.method != "POST":
        return fail("请使用 POST 提交")

    plate = request.POST.get("plate_no") or request.POST.get("plate") or ""
    owner = request.POST.get("owner") or ""
    try:
        vehicle, created, linked = save_owner(plate, owner)
    except OwnerError as exc:
        return fail(str(exc), errors={"owner": [str(exc)]})

    log_action(
        request,
        "补填车主",
        target=vehicle.plate_no,
        detail=f"车主 {vehicle.owner}（{'新建档案' if created else '更新档案'}，回填 {linked} 条记录）",
    )
    return ok(
        {
            "plate_no": vehicle.plate_no,
            "owner": vehicle.owner,
            "created": created,
            "linked": linked,
            "message": f"{vehicle.plate_no} 车主已保存：{vehicle.owner}",
        }
    )


@admin_required
def record_export(request):
    qs, _filters = _queryset(request)
    filename = f"parking_records_{timezone.localtime():%Y%m%d_%H%M}.xlsx"
    log_action(request, "导出记录", target=filename, detail=f"共 {qs.count()} 条")
    return records_to_excel(qs[:5000], filename=filename)


@ajax_view
@admin_required
def record_void(request):
    """批量作废：ids 支持逗号分隔。"""
    if request.method != "POST":
        return fail("请使用 POST 提交")
    raw_ids = request.POST.get("ids") or request.POST.get("id") or ""
    ids = [int(i) for i in str(raw_ids).replace("，", ",").split(",") if str(i).strip().isdigit()]
    if not ids:
        return fail("请选择要作废的记录")

    records = list(models.ParkingRecord.objects.filter(id__in=ids).exclude(status="void"))
    if not records:
        return fail("所选记录已作废或不存在")

    count = 0
    for record in records:
        if record.status == "in":
            record.status = "void"
            record.exit_time = timezone.now()
            record.save(update_fields=["status", "exit_time"])
        else:
            record.status = "void"
            record.save(update_fields=["status"])
        if record.space_id:
            space = record.space
            space.status = "free"
            space.current_record = None
            space.save(update_fields=["status", "current_record"])
        count += 1

    log_action(request, "作废记录", target=f"{count} 条", detail=f"IDs: {ids}")
    return ok({"count": count, "message": f"已作废 {count} 条记录"})
