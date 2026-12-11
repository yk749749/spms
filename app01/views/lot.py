# app01/views/lot.py
"""车场与车位（扩展功能 1：车位级管理 + 可视化车位图）。"""

import logging

from django.shortcuts import render

from app01 import models
from app01.utils.ajax import ajax_view, fail, form_errors, ok
from app01.utils.decorators import admin_required
from app01.forms import ParkingLotForm, ParkingSpaceForm

logger = logging.getLogger("spms")


@admin_required
def lot_list(request):
    lots = models.ParkingLot.objects.all().order_by("id")
    return render(request, "lot/index.html", {"lots": lots})


@ajax_view
@admin_required
def lot_form(request):
    lid = request.GET.get("id")
    instance = models.ParkingLot.objects.filter(id=lid).first() if lid else None
    form = ParkingLotForm(instance=instance)
    html = render(request, "lot/_form.html", {"form": form, "instance": instance}).content.decode("utf-8")
    return ok({"html": html})


@ajax_view
@admin_required
def lot_save(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")
    lid = request.POST.get("id") or None
    instance = models.ParkingLot.objects.filter(id=lid).first() if lid else None
    form = ParkingLotForm(data=request.POST, instance=instance)
    if not form.is_valid():
        return fail("表单校验未通过", errors=form_errors(form))
    lot = form.save()
    return ok({"id": lot.id, "message": "车场信息已保存"})


@admin_required
def space_page(request):
    lots = models.ParkingLot.objects.all().order_by("id")
    lot_id = request.GET.get("lot")
    lot = models.ParkingLot.objects.filter(id=lot_id).first() if lot_id else lots.first()

    spaces = []
    if lot:
        spaces = list(models.ParkingSpace.objects.filter(lot=lot).order_by("zone", "code"))

    # 车位图按区域分组，前端渲染成网格
    zones = {}
    for space in spaces:
        zones.setdefault(space.zone or "A", []).append(space)

    stats = {
        "total": len(spaces),
        "free": sum(1 for s in spaces if s.status == "free"),
        "occupied": sum(1 for s in spaces if s.status == "occupied"),
        "disabled": sum(1 for s in spaces if s.status == "disabled"),
    }

    return render(
        request,
        "lot/spaces.html",
        {
            "lots": lots,
            "lot": lot,
            "zones": zones,
            "stats": stats,
            "space_status": models.ParkingSpace.STATUS_CHOICES,
        },
    )


@ajax_view
@admin_required
def space_save(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")
    sid = request.POST.get("id") or None
    instance = models.ParkingSpace.objects.filter(id=sid).first() if sid else None
    form = ParkingSpaceForm(data=request.POST, instance=instance)
    if not form.is_valid():
        return fail("表单校验未通过", errors=form_errors(form))
    space = form.save()
    return ok({"id": space.id, "message": f"车位 {space} 已保存"})


@ajax_view
@admin_required
def space_delete(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")
    sid = request.POST.get("id")
    space = models.ParkingSpace.objects.filter(id=sid).first()
    if not space:
        return fail("车位不存在")
    if space.status == "occupied":
        return fail("车位仍被占用，不能删除")
    code = str(space)
    space.delete()
    return ok({"message": f"已删除车位 {code}"})
