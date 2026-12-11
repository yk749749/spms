# app01/templatetags/spms_tags.py
"""模板过滤器：状态徽标、金额、车牌样式等展示细节，避免模板里堆 if-else。"""

from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()

STATUS_CLASS = {
    "in": "status-in",
    "paid": "status-paid",
    "free": "status-free",
    "card": "status-card",
    "abnormal": "status-abnormal",
    "void": "status-void",
    "unhandled": "status-unhandled",
    "handled": "status-handled",
}


@register.filter
def status_class(value):
    return STATUS_CLASS.get(value, "status-free")


@register.filter
def money(value):
    try:
        return f"{Decimal(str(value or 0)):.2f}"
    except (InvalidOperation, ValueError):
        return "0.00"


@register.filter
def pct(value):
    try:
        return f"{float(value or 0):.1f}"
    except (TypeError, ValueError):
        return "0.0"
