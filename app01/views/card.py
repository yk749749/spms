# app01/views/card.py
"""月卡管理（需求 §4）。

- 列表：车牌搜索 + 状态筛选 + 分页，附带“7 天内到期”提醒；
- 新增 / 编辑：弹窗 + Ajax，到期日期早于生效日期时报字段级错误；
- Excel 批量导入：已存在有效月卡的车牌跳过并统计；
- 续费：直接改到期日期并留操作日志。
"""

import logging
from datetime import date, timedelta

from django.db.models import Q
from django.shortcuts import render

from app01 import models
from app01.forms import MonthlyCardForm
from app01.utils.ajax import ajax_view, fail, form_errors, ok
from app01.utils.decorators import admin_required
from app01.utils.excel import card_template_response, read_card_rows
from app01.utils.oplog import log_action
from app01.utils.pagination import Pagination
from app01.utils.plate import is_valid_plate, normalize_plate

logger = logging.getLogger("spms")


def _queryset(request):
    qs = models.MonthlyCard.objects.select_related("vehicle").order_by("-id")
    keyword = request.GET.get("q", "").strip()
    if keyword:
        qs = qs.filter(Q(plate_no__icontains=keyword) | Q(vehicle__owner__icontains=keyword))
    status = request.GET.get("status", "").strip()
    if status:
        qs = qs.filter(status=status)
    only_expiring = request.GET.get("expiring") == "1"
    if only_expiring:
        today = date.today()
        qs = qs.filter(status="active", end_date__gte=today, end_date__lte=today + timedelta(days=7))
    return qs, keyword, status


def _context(request):
    qs, keyword, status = _queryset(request)
    page_object = Pagination(request, qs, page_size=8)
    today = date.today()
    return {
        "queryset": page_object.page_queryset,
        "page_string": page_object.html(always_show=True),
        "total_count": page_object.total_count,
        "keyword": keyword,
        "status": status,
        "expiring": request.GET.get("expiring", ""),
        "status_choices": models.MonthlyCard.STATUS_CHOICES,
        "today": today,
        "expiring_count": models.MonthlyCard.objects.filter(
            status="active", end_date__gte=today, end_date__lte=today + timedelta(days=7)
        ).count(),
    }


def card_list(request):
    return render(request, "card/list.html", _context(request))


@ajax_view
def card_fragment(request):
    ctx = _context(request)
    rows = render(request, "card/_rows.html", ctx).content.decode("utf-8")
    return ok({"rows": rows, "pagination": ctx["page_string"], "total": ctx["total_count"]})


@ajax_view
@admin_required
def card_form(request):
    cid = request.GET.get("id")
    instance = models.MonthlyCard.objects.filter(id=cid).first() if cid else None
    form = MonthlyCardForm(instance=instance)
    html = render(request, "card/_form.html", {"form": form, "instance": instance}).content.decode("utf-8")
    return ok({"html": html, "id": instance.id if instance else None})


@ajax_view
@admin_required
def card_save(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")

    cid = request.POST.get("id") or None
    instance = models.MonthlyCard.objects.filter(id=cid).first() if cid else None
    form = MonthlyCardForm(data=request.POST, instance=instance)
    if not form.is_valid():
        return fail("表单校验未通过", errors=form_errors(form))

    card = form.save(commit=False)
    card.created_by = request.user
    card.plate_no = card.vehicle.plate_no
    # 车主姓名：办卡时顺手补进车辆档案（留空则不动原值）
    owner = (form.cleaned_data.get("owner") or "").strip()
    if owner and card.vehicle_id and card.vehicle.owner != owner:
        card.vehicle.owner = owner
        card.vehicle.save(update_fields=["owner", "update_time"])
    # 日期过期时自动落为已到期，避免列表里“生效中但已过期”的脏数据
    if card.status == "active" and card.end_date < date.today():
        card.status = "expired"
    card.save()
    log_action(request, "保存月卡", target=card.plate_no, detail=f"{card.start_date}~{card.end_date} 金额 {card.amount}")
    return ok({"id": card.id, "message": "月卡保存成功"})


@ajax_view
@admin_required
def card_delete(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")
    cid = request.POST.get("id")
    card = models.MonthlyCard.objects.filter(id=cid).first()
    if not card:
        return fail("月卡不存在")
    plate = card.plate_no
    card.delete()
    log_action(request, "删除月卡", target=plate)
    return ok({"message": f"已删除 {plate} 的月卡"})


@ajax_view
@admin_required
def card_renew(request):
    """续费：传入 id 与 new_end_date，直接延长到期日期。"""
    if request.method != "POST":
        return fail("请使用 POST 提交")
    cid = request.POST.get("id")
    new_end = request.POST.get("new_end_date", "").strip()
    card = models.MonthlyCard.objects.filter(id=cid).first()
    if not card:
        return fail("月卡不存在")
    if not new_end:
        return fail("请选择新的到期日期", errors={"new_end_date": ["请选择新的到期日期"]})
    try:
        from datetime import datetime

        end_date = datetime.strptime(new_end.replace("/", "-"), "%Y-%m-%d").date()
    except ValueError:
        return fail("日期格式不正确", errors={"new_end_date": ["日期格式不正确"]})

    if end_date <= card.end_date:
        return fail("新到期日期必须晚于当前到期日期", errors={"new_end_date": ["请选择更晚的日期"]})

    old_end = card.end_date
    card.end_date = end_date
    card.status = "active"
    card.save(update_fields=["end_date", "status"])
    log_action(request, "月卡续费", target=card.plate_no, detail=f"{old_end} → {end_date}")
    return ok({"message": f"{card.plate_no} 已续费至 {end_date}"})


@ajax_view
@admin_required
def card_import(request):
    """Excel 批量导入月卡。"""
    if request.method != "POST":
        return fail("请使用 POST 提交")
    upload = request.FILES.get("file")
    if not upload:
        return fail("请选择要导入的 Excel 文件", errors={"file": ["请选择文件"]})
    if not upload.name.lower().endswith((".xlsx", ".xlsm")):
        return fail("仅支持 .xlsx 文件", errors={"file": ["仅支持 .xlsx 文件"]})

    try:
        rows = read_card_rows(upload)
    except ValueError as exc:
        return fail(str(exc), errors={"file": [str(exc)]})
    except Exception as exc:  # noqa: BLE001
        logger.error("月卡导入解析失败：%s", exc)
        return fail("文件解析失败，请使用模板格式", errors={"file": ["文件解析失败"]})

    created = skipped = failed = 0
    errors = []
    today = date.today()

    for row in rows:
        plate = normalize_plate(row["plate_no"])
        if not is_valid_plate(plate):
            failed += 1
            errors.append(f"第 {row['row']} 行车牌格式不正确：{row['plate_no']}")
            continue
        if row["end_date"] < row["start_date"]:
            failed += 1
            errors.append(f"第 {row['row']} 行到期日期早于生效日期")
            continue

        vehicle, vehicle_created = models.Vehicle.objects.get_or_create(
            plate_no=plate,
            defaults={"owner": "导入车辆", "phone": "", "car_type": "small", "remark": "月度导入自动建档"},
        )

        exists = models.MonthlyCard.objects.filter(
            vehicle=vehicle, status="active", start_date__lte=today, end_date__gte=today
        ).exists()
        if exists:
            skipped += 1
            continue

        models.MonthlyCard.objects.create(
            vehicle=vehicle,
            plate_no=plate,
            start_date=row["start_date"],
            end_date=row["end_date"],
            amount=row["amount"],
            remark=row["remark"],
            created_by=request.user,
        )
        created += 1
        if vehicle_created:
            errors.append(f"第 {row['row']} 行：车牌 {plate} 无档案，已自动建档")

    log_action(request, "导入月卡", target=upload.name, detail=f"新增 {created}，跳过 {skipped}，失败 {failed}")
    return ok(
        {
            "created": created,
            "skipped": skipped,
            "failed": failed,
            "messages": errors,
            "message": f"导入完成：新增 {created} 条，跳过 {skipped} 条，失败 {failed} 条",
        }
    )


@admin_required
def card_template(request):
    return card_template_response()
