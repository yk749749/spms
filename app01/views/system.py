# app01/views/system.py
"""系统管理：计费规则、用户、操作日志、交接班。

计费规则单独成页（需求 §5.6：规则写库，不散落在视图里）；
操作日志覆盖补录、作废、导入、配置变更等动作；
交接班按收费员 + 当日已收费记录汇总（扩展功能 2）。
"""

import logging
from datetime import datetime, timedelta

from django.db.models import Count, Q, Sum
from django.shortcuts import render
from django.utils import timezone

from app01 import models
from app01.forms import BillingRuleForm, UserForm
from app01.utils.ajax import ajax_view, fail, form_errors, ok
from app01.utils.decorators import admin_required
from app01.utils.oplog import log_action
from app01.utils.pagination import Pagination

logger = logging.getLogger("spms")


# ---------------------------------------------------------------------------
# 计费规则
# ---------------------------------------------------------------------------
@admin_required
def rule_page(request):
    rule = models.BillingRule.objects.filter(is_active=True).order_by("id").first()
    if rule:
        form = BillingRuleForm(instance=rule)
    else:
        form = BillingRuleForm(initial={
            "name": "默认计费规则", "free_minutes": 15, "unit_minutes": 15,
            "first_period_minutes": 60, "first_period_price": 5,
            "extra_hour_price": 2, "daily_cap": 30, "is_active": True,
        })
    history = models.BillingRule.objects.order_by("-update_time")[:10]
    return render(request, "system/rule.html", {"form": form, "rule": rule, "history": history})


@ajax_view
@admin_required
def rule_save(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")
    rule = models.BillingRule.objects.filter(is_active=True).order_by("id").first()
    form = BillingRuleForm(data=request.POST, instance=rule)
    if not form.is_valid():
        return fail("规则校验未通过", errors=form_errors(form))

    new_rule = form.save(commit=False)
    if new_rule.is_active:
        models.BillingRule.objects.exclude(pk=new_rule.pk or 0).update(is_active=False)
    new_rule.save()
    log_action(
        request, "修改计费规则", target=new_rule.name,
        detail=f"免费 {new_rule.free_minutes} 分钟，首段 {new_rule.first_period_price} 元，"
               f"后续 {new_rule.extra_hour_price} 元/小时，封顶 {new_rule.daily_cap} 元",
    )
    return ok({"message": "计费规则已保存"})


# ---------------------------------------------------------------------------
# 用户管理
# ---------------------------------------------------------------------------
def _user_queryset(request):
    qs = models.User.objects.all().order_by("id")
    keyword = request.GET.get("q", "").strip()
    if keyword:
        qs = qs.filter(Q(username__icontains=keyword) | Q(real_name__icontains=keyword))
    role = request.GET.get("role", "").strip()
    if role:
        qs = qs.filter(role=role)
    return qs, keyword, role


@admin_required
def user_list(request):
    qs, keyword, role = _user_queryset(request)
    page_object = Pagination(request, qs, page_size=8)
    return render(
        request,
        "system/user_list.html",
        {
            "queryset": page_object.page_queryset,
            "page_string": page_object.html(always_show=True),
            "total_count": page_object.total_count,
            "keyword": keyword,
            "role": role,
            "role_choices": models.User.ROLE_CHOICES,
        },
    )


@ajax_view
@admin_required
def user_form(request):
    uid = request.GET.get("id")
    instance = models.User.objects.filter(id=uid).first() if uid else None
    form = UserForm(instance=instance)
    html = render(request, "system/_user_form.html", {"form": form, "instance": instance}).content.decode("utf-8")
    return ok({"html": html, "id": instance.id if instance else None})


@ajax_view
@admin_required
def user_fragment(request):
    qs, keyword, role = _user_queryset(request)
    page_object = Pagination(request, qs, page_size=8)
    ctx = {
        "queryset": page_object.page_queryset,
        "page_string": page_object.html(always_show=True),
        "total_count": page_object.total_count,
        "keyword": keyword,
        "role": role,
        "role_choices": models.User.ROLE_CHOICES,
    }
    rows = render(request, "system/_user_rows.html", ctx).content.decode("utf-8")
    return ok({"rows": rows, "pagination": ctx["page_string"], "total": ctx["total_count"]})


@ajax_view
@admin_required
def user_save(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")
    uid = request.POST.get("id") or None
    instance = models.User.objects.filter(id=uid).first() if uid else None
    form = UserForm(data=request.POST, instance=instance)
    if not form.is_valid():
        return fail("表单校验未通过", errors=form_errors(form))

    user = form.save()
    log_action(request, "保存用户", target=user.username, detail=f"角色 {user.get_role_display()}")
    return ok({"id": user.id, "message": "用户已保存"})


@ajax_view
@admin_required
def user_delete(request):
    if request.method != "POST":
        return fail("请使用 POST 提交")
    uid = request.POST.get("id")
    user = models.User.objects.filter(id=uid).first()
    if not user:
        return fail("用户不存在")
    if user.id == request.user.id:
        return fail("不能删除当前登录账号")
    models.User.objects.filter(id=uid).delete()
    log_action(request, "删除用户", target=user.username)
    return ok({"message": "用户已删除"})


# ---------------------------------------------------------------------------
# 操作日志
# ---------------------------------------------------------------------------
def _log_queryset(request):
    qs = models.OperationLog.objects.select_related("operator").order_by("-create_time", "-id")
    keyword = request.GET.get("q", "").strip()
    if keyword:
        qs = qs.filter(Q(username__icontains=keyword) | Q(target__icontains=keyword) | Q(detail__icontains=keyword))
    action = request.GET.get("action", "").strip()
    if action:
        qs = qs.filter(action=action)
    return qs, keyword, action


def log_list(request):
    qs, keyword, action = _log_queryset(request)
    page_object = Pagination(request, qs, page_size=15)
    actions = models.OperationLog.objects.values_list("action", flat=True).distinct().order_by("action")
    return render(
        request,
        "system/log_list.html",
        {
            "queryset": page_object.page_queryset,
            "page_string": page_object.html(always_show=True),
            "total_count": page_object.total_count,
            "keyword": keyword,
            "action": action,
            "actions": actions,
        },
    )


@ajax_view
def log_fragment(request):
    qs, keyword, action = _log_queryset(request)
    page_object = Pagination(request, qs, page_size=15)
    ctx = {
        "queryset": page_object.page_queryset,
        "page_string": page_object.html(always_show=True),
        "total_count": page_object.total_count,
        "keyword": keyword,
        "action": action,
    }
    rows = render(request, "system/_log_rows.html", ctx).content.decode("utf-8")
    return ok({"rows": rows, "pagination": ctx["page_string"], "total": ctx["total_count"]})


# ---------------------------------------------------------------------------
# 交接班
# ---------------------------------------------------------------------------
@admin_required
def shift_page(request):
    today = timezone.localdate()
    day_start = timezone.make_aware(datetime.combine(today, datetime.min.time()))

    # 当日各收费员的已收费汇总
    summaries = (
        models.ParkingRecord.objects.filter(
            exit_time__gte=day_start, status="paid", operator__isnull=False
        )
        .values("operator__username", "operator__real_name", "operator_id")
        .annotate(order_count=Count("id"), amount=Sum("amount"))
        .order_by("-amount")
    )

    shifts = models.Shift.objects.select_related("operator").order_by("-create_time")[:20]
    return render(
        request,
        "system/shift.html",
        {
            "summaries": summaries,
            "shifts": shifts,
            "today": today,
            "total_amount": sum(float(row["amount"] or 0) for row in summaries),
            "total_count": sum(row["order_count"] for row in summaries),
        },
    )


@ajax_view
@admin_required
def shift_settle(request):
    """把某收费员当日收费汇总固化成一条交接班记录。"""
    if request.method != "POST":
        return fail("请使用 POST 提交")
    operator_id = request.POST.get("operator_id")
    remark = request.POST.get("remark", "").strip()

    user = models.User.objects.filter(id=operator_id).first()
    if not user:
        return fail("收费员不存在")

    today = timezone.localdate()
    day_start = timezone.make_aware(datetime.combine(today, datetime.min.time()))
    rows = models.ParkingRecord.objects.filter(
        exit_time__gte=day_start, status="paid", operator=user
    ).aggregate(order_count=Count("id"), amount=Sum("amount"))

    count = rows["order_count"] or 0
    amount = rows["amount"] or 0
    if count == 0:
        return fail("该收费员今日没有收费记录，无需交接")

    shift = models.Shift.objects.create(
        operator=user,
        start_time=day_start,
        end_time=timezone.now(),
        order_count=count,
        amount=amount,
        status="closed",
        remark=remark[:120],
    )
    log_action(request, "交接班结算", target=user.username, detail=f"{count} 笔 / {amount} 元")
    return ok({"message": f"{user.display_name} 交接班完成：{count} 笔，合计 {amount} 元", "id": shift.id})
