# app01/utils/billing.py
"""停车计费纯函数（需求 §五.5：规则封装在此，视图层不写死任何数字）。

规则（默认配置，实际参数全部来自 BillingRule / settings）：
- 免费 15 分钟；
- 首小时 5 元（不足 1 小时按 1 小时）；
- 之后 2 元/小时，按 15 分钟向上取整（即 0.5 元/15 分钟）；
- 单日封顶 30 元；
- 跨天按自然日分别计算（每天重新享受首小时单价、每天单独封顶）。

设计要点：
- 纯函数：只依赖传入的时间与规则对象，方便单元测试；
- 金额用 Decimal 计算，最后统一 quantize 到分；
- 同时返回“人话版”计费明细，直接存进 ParkingRecord.billing_detail。
"""

from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone

TWO_PLACES = Decimal("0.01")


def _money(value):
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _ceil_minutes(seconds):
    """秒 → 分钟，向上取整（停车 1 秒也算 1 分钟）。"""
    return max(0, -(-int(seconds) // 60))


def _duration_text(minutes):
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    if days:
        return f"{days}天{hours}小时{mins}分"
    if hours:
        return f"{hours}小时{mins}分"
    return f"{mins}分"


def _split_by_day(start, end):
    """把 [start, end) 按本地自然日切成若干段，返回 [(段起点, 段终点), ...]。"""
    segments = []
    cursor = start
    while cursor < end:
        local_cursor = timezone.localtime(cursor)
        next_midnight_local = datetime.combine(
            local_cursor.date() + timedelta(days=1), time.min
        )
        # 转成当前时区后再比较，避免 naive/aware 混用
        boundary = timezone.make_aware(next_midnight_local, timezone.get_current_timezone())
        segment_end = min(boundary, end)
        segments.append((cursor, segment_end))
        cursor = segment_end
    return segments


def calculate_fee(entry_time, exit_time, rule):
    """计算停车费。

    :param entry_time: 入场时间（aware datetime）
    :param exit_time: 出场时间（aware datetime）
    :param rule: BillingRule 实例（或任意带同名属性的对象）
    :return: dict(amount, duration_minutes, duration_text, detail, lines, free, day_breakdown)
    """
    if not entry_time or not exit_time or exit_time <= entry_time:
        return {
            "amount": Decimal("0.00"),
            "duration_minutes": 0,
            "duration_text": "0分",
            "detail": "停车时长不足 1 分钟，不产生费用。",
            "lines": [],
            "free": True,
            "day_breakdown": [],
        }

    total_seconds = (exit_time - entry_time).total_seconds()
    total_minutes = _ceil_minutes(total_seconds)
    free_minutes = int(rule.free_minutes)
    unit_minutes = max(1, int(rule.unit_minutes))
    first_period_minutes = max(1, int(rule.first_period_minutes))
    first_price = Decimal(rule.first_period_price)
    extra_hour_price = Decimal(rule.extra_hour_price)
    daily_cap = Decimal(rule.daily_cap)

    # 规则 1：免费时长内直接放行
    if total_minutes <= free_minutes:
        return {
            "amount": Decimal("0.00"),
            "duration_minutes": total_minutes,
            "duration_text": _duration_text(total_minutes),
            "detail": f"停车 {_duration_text(total_minutes)}，未超过免费时长 {free_minutes} 分钟，免费放行。",
            "lines": [],
            "free": True,
            "day_breakdown": [],
        }

    # 免费时长只抵扣一次，从入场时刻开始计
    billable_start = entry_time + timedelta(minutes=free_minutes)
    lines = [
        f"入场 {timezone.localtime(entry_time):%Y-%m-%d %H:%M}，出场 "
        f"{timezone.localtime(exit_time):%Y-%m-%d %H:%M}，合计 {_duration_text(total_minutes)}，"
        f"其中免费 {free_minutes} 分钟。"
    ]

    total_amount = Decimal("0.00")
    breakdown = []

    for index, (seg_start, seg_end) in enumerate(_split_by_day(billable_start, exit_time), start=1):
        if seg_end <= seg_start:
            continue

        raw_minutes = _ceil_minutes((seg_end - seg_start).total_seconds())
        if raw_minutes <= 0:
            continue

        # 规则 2：按计费单位向上取整
        units = -(-raw_minutes // unit_minutes)
        billable_minutes = units * unit_minutes

        # 规则 3：首段（默认 60 分钟）单价 + 后续按小时单价折算到“计费单位”
        if billable_minutes <= first_period_minutes:
            base_amount = first_price
            extra_amount = Decimal("0.00")
        else:
            extra_units = units - (first_period_minutes // unit_minutes)
            extra_amount = _money(extra_units * Decimal(unit_minutes) / Decimal(60) * extra_hour_price)
            base_amount = first_price

        subtotal = _money(base_amount + extra_amount)
        capped = subtotal > daily_cap
        charged = _money(daily_cap if capped else subtotal)
        total_amount += charged

        segment_local_start = timezone.localtime(seg_start)
        segment_local_end = timezone.localtime(seg_end)
        extra_hours = Decimal(units * unit_minutes - first_period_minutes) / Decimal(60)
        text = (
            f"第{index}天 {segment_local_start:%m-%d} "
            f"{segment_local_start:%H:%M}→{segment_local_end:%H:%M}，"
            f"计费 {billable_minutes} 分钟（按 {unit_minutes} 分钟向上取整）："
            f"首段 {first_period_minutes} 分钟 {_money(first_price)} 元"
        )
        if extra_hours > 0:
            text += f" + 后续 {extra_hours.normalize()} 小时 × {_money(extra_hour_price)} 元/小时 = {extra_amount} 元"
        text += f"，小计 {subtotal} 元"
        if capped:
            text += f"，超过单日封顶 {_money(daily_cap)} 元，按封顶计 {charged} 元"
        else:
            text += f"，应收 {charged} 元"
        lines.append(text + "。")

        breakdown.append(
            {
                "index": index,
                "date": segment_local_start.strftime("%Y-%m-%d"),
                "start": segment_local_start.strftime("%H:%M"),
                "end": segment_local_end.strftime("%H:%M"),
                "billable_minutes": billable_minutes,
                "subtotal": float(subtotal),
                "charged": float(charged),
                "capped": capped,
            }
        )

    lines.append(f"合计应收 {_money(total_amount)} 元。")

    return {
        "amount": _money(total_amount),
        "duration_minutes": total_minutes,
        "duration_text": _duration_text(total_minutes),
        "detail": "\n".join(lines),
        "lines": lines,
        "free": False,
        "day_breakdown": breakdown,
    }


def estimate_fee(record, rule, now=None):
    """在场车辆的预估费用（列表刷新时展示，不写库）。"""
    now = now or timezone.now()
    result = calculate_fee(record.entry_time, now, rule)
    result["duration_minutes"] = record.current_duration_minutes
    result["duration_text"] = _duration_text(record.current_duration_minutes)
    return result


def card_detail(card, entry_time, exit_time):
    """月卡车辆的计费明细文本。"""
    return (
        f"月卡有效（{card.start_date:%Y-%m-%d} 至 {card.end_date:%Y-%m-%d}），"
        f"入场 {timezone.localtime(entry_time):%Y-%m-%d %H:%M}，"
        f"出场 {timezone.localtime(exit_time):%Y-%m-%d %H:%M}，免收停车费。"
    )
