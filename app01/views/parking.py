# app01/views/parking.py
"""入场 / 出场核心业务（需求 §5、§6）。

流程要点：
1. 抓拍图先落盘（media/captures/日期/），再识别；
2. 识别置信度低于阈值 / 识别失败 → 返回 need_confirm，由收费员人工确认车牌，
   确认后的记录 source=manual，并记一条“识别低置信”异常；
3. 同车牌 60 秒内重复请求幂等（cache），不重复建单；
4. 已在场车辆再次进场 → “重复入场”异常；
5. 车位已满 → 拒绝入场并记“车位已满”异常；
6. 出场自动配对入场记录，月卡免费、免费时长内免费、其余按计费规则算。
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render
from django.utils import timezone

from app01 import models
from app01.forms import ManualExitForm
from app01.utils.ajax import ajax_view, fail, form_errors, ok
from app01.utils.billing import calculate_fee, card_detail
from app01.utils.files import capture_url, file_url, save_capture
from app01.utils.oplog import log_action
from app01.utils.plate import (
    confidence_level,
    is_valid_plate,
    model_ready,
    normalize_plate,
    recognize,
)

logger = logging.getLogger("spms")


# ---------------------------------------------------------------------------
# 公共工具
# ---------------------------------------------------------------------------
def _current_lot():
    return models.ParkingLot.current()


def _capacity():
    lot = _current_lot()
    total = lot.total_spaces if lot else 100
    occupied = models.ParkingRecord.objects.filter(status="in").count()
    return total, occupied, max(0, total - occupied)


def _record_payload(record):
    return {
        "id": record.id,
        "plate_no": record.plate_no,
        "entry_time": timezone.localtime(record.entry_time).strftime("%Y-%m-%d %H:%M"),
        "exit_time": timezone.localtime(record.exit_time).strftime("%Y-%m-%d %H:%M") if record.exit_time else "",
        "duration_text": record.duration_text,
        "amount": float(record.amount or 0),
        "status": record.status,
        "status_text": record.get_status_display(),
        "source": record.source,
        "source_text": record.get_source_display(),
        "entry_image": file_url(record.entry_image),
        "exit_image": file_url(record.exit_image),
        "vehicle": record.vehicle.owner if record.vehicle else "",
    }


def _resolve_capture(image_path):
    """只接受本项目 captures/ 下的相对路径，防止前端传任意路径。"""
    if not image_path:
        return None
    path = str(image_path).replace("\\", "/").lstrip("/")
    if not path.startswith("captures/") or ".." in path:
        return None
    storage = models.ParkingRecord._meta.get_field("entry_image").storage
    return path if storage.exists(path) else None


def _assign_space(record):
    """有空闲车位就分配一个，并置为占用。"""
    lot = _current_lot()
    if not lot:
        return None
    space = models.ParkingSpace.objects.filter(lot=lot, status="free").order_by("zone", "code").first()
    if not space:
        return None
    space.status = "occupied"
    space.current_record = record
    space.save(update_fields=["status", "current_record"])
    return space


def _release_space(record):
    if record.space_id:
        space = record.space
        space.status = "free"
        space.current_record = None
        space.save(update_fields=["status", "current_record"])


def _create_anomaly(plate_no, anomaly_type, description, record=None):
    models.Anomaly.objects.create(
        record=record,
        plate_no=plate_no or "",
        anomaly_type=anomaly_type,
        description=description[:200],
    )


def _identify(request):
    """识别或人工确认车牌。

    返回 (plate, confidence, image_path, low_confidence, manual, error_payload)
    - low_confidence=True 表示需要收费员确认（前端弹窗）
    - manual=True 表示本次是“收费员已确认”的提交，可以直接建单/结算
    """
    manual_plate = normalize_plate(request.POST.get("plate") or "")
    image_path = _resolve_capture(request.POST.get("image_path") or "")
    image_file = request.FILES.get("image")
    confidence = None
    low_confidence = False

    # 人工确认：车牌由收费员给出，不再跑模型（若同时上传了新图才存图）
    if request.POST.get("confirmed") == "1" and manual_plate:
        if not is_valid_plate(manual_plate):
            return None, None, None, False, False, fail("车牌号格式不正确", errors={"plate": ["车牌号格式不正确"]})
        if image_file:
            image_path = save_capture(image_file, prefix="manual")
        return manual_plate, None, image_path, False, True, None

    # 自动识别：必须有图片
    if not image_file:
        return None, None, None, False, False, fail("请先抓拍图片", errors={"image": ["请先抓拍图片"]})

    image_bytes = image_file.read()
    image_file.seek(0)
    image_path = save_capture(image_file)

    threshold = float(settings.PLATE_CONFIDENCE_THRESHOLD)
    result = recognize(image_bytes)

    confidence = result.get("confidence") or 0.0
    plate = normalize_plate(result.get("plate"))
    low_confidence = (not result.get("ok")) or confidence < threshold

    if low_confidence:
        return plate, confidence, image_path, True, False, None

    if not is_valid_plate(plate):
        return plate, confidence, image_path, True, False, None

    return plate, confidence, image_path, False, False, None


def _need_confirm(plate, confidence, image_path, message, extra=None):
    data = {
        "need_confirm": True,
        "plate": plate or "",
        "confidence": round(float(confidence or 0), 4),
        "confidence_text": f"{float(confidence or 0) * 100:.1f}%",
        "level": confidence_level(confidence),
        "image_path": image_path or "",
        "image_url": capture_url(image_path) if image_path else "",
        "message": message,
    }
    if extra:
        data.update(extra)
    return ok(data)


# ---------------------------------------------------------------------------
# 页面
# ---------------------------------------------------------------------------
def entry_page(request):
    total, occupied, available = _capacity()
    return render(
        request,
        "parking/entry.html",
        {
            "lot": _current_lot(),
            "total": total,
            "occupied": occupied,
            "available": available,
            "model_ready": model_ready(),
            "threshold": settings.PLATE_CONFIDENCE_THRESHOLD,
            "recent": models.ParkingRecord.objects.filter(status="in").order_by("-entry_time")[:5],
        },
    )


def exit_page(request):
    total, occupied, available = _capacity()
    return render(
        request,
        "parking/exit.html",
        {
            "lot": _current_lot(),
            "total": total,
            "occupied": occupied,
            "available": available,
            "model_ready": model_ready(),
            "threshold": settings.PLATE_CONFIDENCE_THRESHOLD,
            "in_field": models.ParkingRecord.objects.filter(status="in").order_by("-entry_time")[:8],
            "rule": models.BillingRule.current(),
        },
    )


# ---------------------------------------------------------------------------
# 入场
# ---------------------------------------------------------------------------
@ajax_view
def entry_recognize(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")

    plate, confidence, image_path, low_confidence, manual, error = _identify(request)
    if error is not None:
        return error

    if low_confidence:
        reason = "未能识别到车牌" if not plate else "识别置信度较低，请人工确认车牌"
        return _need_confirm(plate, confidence, image_path, reason)

    # 幂等窗口
    cache_key = f"entry:{plate}"
    cached = cache.get(cache_key)
    open_record = models.ParkingRecord.open_record(plate)
    if cached and open_record and timezone.now().timestamp() - cached.get("ts", 0) <= settings.PLATE_IDEMPOTENT_SECONDS:
        total, occupied, available = _capacity()
        return ok(
            {
                "action": "entry",
                "duplicate_request": True,
                "message": "重复请求已忽略（60 秒幂等）",
                "total": total,
                "occupied": occupied,
                "available": available,
                "need_owner": not bool(open_record.vehicle and open_record.vehicle.owner),
                "owner": open_record.vehicle.owner if open_record.vehicle else "",
                **_record_payload(open_record),
                "confidence": confidence,
                "image_url": capture_url(image_path),
            }
        )

    if open_record:
        _create_anomaly(plate, "duplicate_entry", "车辆仍在场内，再次触发入场", open_record)
        return fail("该车牌已在场内，已记录“重复入场”异常", data=_record_payload(open_record))

    total, occupied, available = _capacity()
    if available <= 0:
        _create_anomaly(plate, "lot_full", "车位已满，拒绝入场")
        return fail("车位已满，拒绝入场", data={"available": 0, "total": total})

    now = timezone.now()
    vehicle = models.Vehicle.objects.filter(plate_no=plate).first()
    card = vehicle.valid_card(now.date()) if vehicle else None

    record = models.ParkingRecord.objects.create(
        plate_no=plate,
        vehicle=vehicle,
        monthly_card=card,
        entry_time=now,
        status="in",
        source="manual" if manual else "auto",
        entry_image=image_path,
        entry_confidence=confidence,
        entry_operator=request.user,
    )
    space = _assign_space(record)
    if space:
        record.space = space
        record.save(update_fields=["space"])

    cache.set(cache_key, {"record_id": record.id, "ts": now.timestamp()}, timeout=settings.PLATE_IDEMPOTENT_SECONDS)

    if manual:
        _create_anomaly(plate, "low_confidence", "识别失败/低置信，已人工确认车牌入场", record)
        log_action(request, "人工确认入场", target=plate, detail=f"车位 {space or '未分配'}，置信度 {confidence or '人工'}")

    logger.info("入场 plate=%s confidence=%s operator=%s", plate, confidence, request.user.username)
    total, occupied, available = _capacity()
    return ok(
        {
            "action": "entry",
            "duplicate_request": False,
            "message": f"{plate} 入场成功",
            "plate": plate,
            "confidence": confidence,
            "confidence_text": "人工确认" if manual else f"{(confidence or 0) * 100:.1f}%",
            "level": confidence_level(confidence, manual=manual),
            "image_url": capture_url(image_path),
            "total": total,
            "occupied": occupied,
            "available": available,
            "space": str(space) if space else "",
            "card_valid": bool(card),
            "card_end": card.end_date.strftime("%Y-%m-%d") if card else "",
            # 识别入场的新车往往没有车辆档案/车主姓名，前端据此显示“补填车主”输入框
            "need_owner": not bool(vehicle and vehicle.owner),
            "owner": vehicle.owner if vehicle else "",
            **_record_payload(record),
        }
    )


# ---------------------------------------------------------------------------
# 出场
# ---------------------------------------------------------------------------
def _settle(request, record, plate, confidence, image_path, manual=False, remark=""):
    """结算一条在场记录：算费 + 落库 + 释放车位。"""
    now = timezone.now()
    exit_date = now.date()

    card = None
    if record.vehicle:
        card = record.vehicle.valid_card(exit_date)

    if card:
        amount = 0
        detail = card_detail(card, record.entry_time, now)
        status = "card"
        lines = [detail]
    else:
        fee = calculate_fee(record.entry_time, now, models.BillingRule.current())
        amount = float(fee["amount"])
        detail = fee["detail"]
        lines = fee["lines"]
        status = "free" if fee["free"] or amount <= 0 else "paid"

    record.exit_time = now
    record.duration_minutes = int((now - record.entry_time).total_seconds() // 60)
    record.amount = amount
    record.billing_detail = detail
    record.status = status
    record.exit_confidence = confidence
    record.operator = request.user
    if image_path:
        record.exit_image = image_path
    if manual:
        record.source = "manual"
    if remark:
        record.remark = remark[:120]
    record.save()
    _release_space(record)

    if manual:
        log_action(request, "人工出场", target=plate, detail=f"入场 {record.entry_time:%Y-%m-%d %H:%M}，应收 {amount} 元")

    logger.info("出场 plate=%s amount=%s status=%s operator=%s", plate, amount, status, request.user.username)
    return {
        "action": "exit",
        "message": f"{plate} 出场结算完成",
        "amount": round(float(amount), 2),
        "amount_text": f"¥{float(amount):.2f}",
        "billing_detail": detail,
        "lines": lines,
        "duration_text": record.duration_text,
        "status": status,
        "status_text": record.get_status_display(),
        "card_valid": bool(card),
        "confidence": confidence,
        "confidence_text": f"{(confidence or 0) * 100:.1f}%" if confidence is not None else "人工确认",
        "level": confidence_level(confidence, manual=confidence is None),
        "image_url": file_url(record.exit_image),
        **_record_payload(record),
    }


@ajax_view
def exit_recognize(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")

    plate, confidence, image_path, low_confidence, manual, error = _identify(request)
    if error is not None:
        return error

    if low_confidence:
        reason = "未能识别到车牌" if not plate else "识别置信度较低，请人工确认车牌"
        return _need_confirm(plate, confidence, image_path, reason)

    cache_key = f"exit:{plate}"
    cached = cache.get(cache_key)
    if cached and timezone.now().timestamp() - cached.get("ts", 0) <= settings.PLATE_IDEMPOTENT_SECONDS:
        settled = models.ParkingRecord.objects.filter(id=cached.get("record_id")).first()
        if settled:
            return ok(
                {
                    "action": "exit",
                    "duplicate_request": True,
                    "message": "该车刚刚已完成出场结算",
                    "amount": float(settled.amount or 0),
                    "amount_text": f"¥{float(settled.amount or 0):.2f}",
                    "billing_detail": settled.billing_detail,
                    "status_text": settled.get_status_display(),
                    **_record_payload(settled),
                }
            )

    record = models.ParkingRecord.open_record(plate)
    if not record:
        _create_anomaly(plate, "no_entry", "出场时未找到未结束的入场记录")
        return fail(
            "未找到该车的入场记录，请人工补录入场时间后结算",
            data={
                "need_manual": True,
                "plate_no": plate,
                "confidence": confidence,
                "image_path": image_path or "",
                "image_url": capture_url(image_path) if image_path else "",
            },
        )

    payload = _settle(request, record, plate, confidence, image_path, manual=manual)
    cache.set(cache_key, {"record_id": record.id, "ts": timezone.now().timestamp()}, timeout=settings.PLATE_IDEMPOTENT_SECONDS)

    if manual:
        _create_anomaly(plate, "low_confidence", "识别失败/低置信，已人工确认车牌出场", record)

    return ok(payload)


@ajax_view
def exit_manual(request):
    """无入场记录：人工补录入场时间后直接结算。"""
    if request.method != "POST":
        return fail("请使用 POST 提交")

    form = ManualExitForm(data=request.POST)
    if not form.is_valid():
        return fail("请检查补录信息", errors=form_errors(form))

    plate = form.cleaned_data["plate_no"]
    entry_time = form.cleaned_data["entry_time"]
    remark = form.cleaned_data.get("remark") or ""
    image_path = _resolve_capture(request.POST.get("image_path") or "")

    record = models.ParkingRecord.open_record(plate)
    if record:
        # 期间又被正常入场了：直接按该记录结算，不重复建单
        payload = _settle(request, record, plate, None, image_path, manual=True, remark=remark)
    else:
        now = timezone.now()
        vehicle = models.Vehicle.objects.filter(plate_no=plate).first()
        card = vehicle.valid_card(now.date()) if vehicle else None
        record = models.ParkingRecord.objects.create(
            plate_no=plate,
            vehicle=vehicle,
            monthly_card=card,
            entry_time=entry_time,
            status="in",
            source="manual",
            entry_operator=request.user,
            remark=remark,
        )
        payload = _settle(request, record, plate, None, image_path, manual=True, remark=remark)

    # 把该车最近的“无入场记录”异常标记为已处理，并关联到补录后的记录
    anomaly = models.Anomaly.objects.filter(plate_no=plate, anomaly_type="no_entry", status="unhandled").order_by("-id").first()
    if anomaly:
        anomaly.status = "handled"
        anomaly.record = record
        anomaly.handled_by = request.user
        anomaly.handled_at = timezone.now()
        anomaly.handle_note = "已补录入场时间并结算"
        anomaly.save()

    log_action(request, "补录入场", target=plate, detail=f"入场时间 {entry_time:%Y-%m-%d %H:%M}，{remark}")
    return ok(payload)
