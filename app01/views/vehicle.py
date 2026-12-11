# app01/views/vehicle.py
"""车辆档案管理（需求 §3）。

交互约定：
- 列表：搜索 + 分页；
- 新增 / 编辑：同一个弹窗表单（/vehicle/form/ 返回表单 HTML），
  Ajax 提交到 /vehicle/save/，成功后不跳页，只刷新表格片段；
- 删除：二次确认后异步执行。
"""

import logging

from django.db.models import Q
from django.shortcuts import render

from app01 import models
from app01.forms import VehicleForm
from app01.utils.ajax import ajax_view, fail, form_errors, ok
from app01.utils.decorators import admin_required
from app01.utils.pagination import Pagination

logger = logging.getLogger("spms")


def _queryset(request):
    qs = models.Vehicle.objects.all().order_by("-id")
    keyword = request.GET.get("q", "").strip()
    if keyword:
        qs = qs.filter(Q(plate_no__icontains=keyword) | Q(owner__icontains=keyword) | Q(phone__icontains=keyword))
    return qs, keyword


def _context(request):
    qs, keyword = _queryset(request)
    page_object = Pagination(request, qs, page_size=8)
    return {
        "queryset": page_object.page_queryset,
        "page_string": page_object.html(always_show=True),
        "total_count": page_object.total_count,
        "keyword": keyword,
        "car_types": models.Vehicle.CAR_TYPES,
        "page_object": page_object,
    }


def vehicle_list(request):
    return render(request, "vehicle/list.html", _context(request))


@ajax_view
def vehicle_fragment(request):
    """局部刷新：只返回表格行与分页 HTML。"""
    ctx = _context(request)
    rows = render(request, "vehicle/_rows.html", ctx).content.decode("utf-8")
    return ok({"rows": rows, "pagination": ctx["page_string"], "total": ctx["total_count"]})


@ajax_view
@admin_required
def vehicle_form(request):
    """返回弹窗表单 HTML；带 id 表示编辑。"""
    vid = request.GET.get("id")
    instance = models.Vehicle.objects.filter(id=vid).first() if vid else None
    form = VehicleForm(instance=instance)
    html = render(
        request,
        "vehicle/_form.html",
        {"form": form, "instance": instance},
    ).content.decode("utf-8")
    return ok({"html": html, "id": instance.id if instance else None})


@ajax_view
@admin_required
def vehicle_save(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")

    vid = request.POST.get("id") or None
    instance = models.Vehicle.objects.filter(id=vid).first() if vid else None
    form = VehicleForm(data=request.POST, files=request.FILES, instance=instance)
    if not form.is_valid():
        return fail("表单校验未通过", errors=form_errors(form))

    vehicle = form.save()
    logger.info("保存车辆 plate=%s by=%s", vehicle.plate_no, request.user.username)
    return ok(
        {
            "id": vehicle.id,
            "plate_no": vehicle.plate_no,
            "message": "保存成功",
        }
    )


@ajax_view
@admin_required
def vehicle_delete(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")
    vid = request.POST.get("id")
    vehicle = models.Vehicle.objects.filter(id=vid).first()
    if not vehicle:
        return fail("车辆不存在或已被删除")
    if models.ParkingRecord.objects.filter(plate_no=vehicle.plate_no, status="in").exists():
        return fail("该车辆仍在场内，不能删除档案")
    plate = vehicle.plate_no
    vehicle.delete()
    logger.info("删除车辆 plate=%s by=%s", plate, request.user.username)
    return ok({"message": f"已删除车辆 {plate}"})
