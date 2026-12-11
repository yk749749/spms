# spms/urls.py
"""全局路由表。

约定：所有以 Ajax 调用的接口都放在 /api 语义的分组里（vehicle/card/parking/...），
统一由 app01.views 下的模块提供，返回 {"status": ..., "data": ..., "error": ...}。
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path

from app01.views import (
    account,
    anomaly,
    card,
    home,
    lot,
    parking,
    record,
    stats,
    system,
    vehicle,
)

urlpatterns = [
    path("admin/", admin.site.urls),

    # 认证
    path("login/", account.login, name="login"),
    path("logout/", account.logout, name="logout"),
    path("captcha/", account.image_code, name="captcha"),

    # 首页
    path("", home.index, name="index"),

    # 车辆档案
    path("vehicle/list/", vehicle.vehicle_list, name="vehicle_list"),
    path("vehicle/fragment/", vehicle.vehicle_fragment, name="vehicle_fragment"),
    path("vehicle/form/", vehicle.vehicle_form, name="vehicle_form"),
    path("vehicle/save/", vehicle.vehicle_save, name="vehicle_save"),
    path("vehicle/delete/", vehicle.vehicle_delete, name="vehicle_delete"),

    # 月卡
    path("card/list/", card.card_list, name="card_list"),
    path("card/fragment/", card.card_fragment, name="card_fragment"),
    path("card/form/", card.card_form, name="card_form"),
    path("card/save/", card.card_save, name="card_save"),
    path("card/delete/", card.card_delete, name="card_delete"),
    path("card/renew/", card.card_renew, name="card_renew"),
    path("card/import/", card.card_import, name="card_import"),
    path("card/template/", card.card_template, name="card_template"),

    # 入场 / 出场
    path("parking/entry/", parking.entry_page, name="entry_page"),
    path("parking/entry/recognize/", parking.entry_recognize, name="entry_recognize"),
    path("parking/exit/", parking.exit_page, name="exit_page"),
    path("parking/exit/recognize/", parking.exit_recognize, name="exit_recognize"),
    path("parking/exit/manual/", parking.exit_manual, name="exit_manual"),

    # 停车记录
    path("record/list/", record.record_list, name="record_list"),
    path("record/fragment/", record.record_fragment, name="record_fragment"),
    path("record/detail/", record.record_detail, name="record_detail"),
    path("record/owner/", record.record_owner, name="record_owner"),
    path("record/export/", record.record_export, name="record_export"),
    path("record/void/", record.record_void, name="record_void"),

    # 异常台账
    path("anomaly/list/", anomaly.anomaly_list, name="anomaly_list"),
    path("anomaly/fragment/", anomaly.anomaly_fragment, name="anomaly_fragment"),
    path("anomaly/handle/", anomaly.anomaly_handle, name="anomaly_handle"),

    # 数据看板
    path("stats/", stats.stats_page, name="stats_page"),
    path("stats/data/", stats.stats_data, name="stats_data"),
    path("stats/day/", stats.stats_day, name="stats_day"),

    # 车场与车位
    path("lot/list/", lot.lot_list, name="lot_list"),
    path("lot/form/", lot.lot_form, name="lot_form"),
    path("lot/save/", lot.lot_save, name="lot_save"),
    path("lot/spaces/", lot.space_page, name="space_page"),
    path("lot/space/save/", lot.space_save, name="space_save"),
    path("lot/space/delete/", lot.space_delete, name="space_delete"),

    # 系统：计费规则、用户、操作日志、交接班
    path("system/rule/", system.rule_page, name="rule_page"),
    path("system/rule/save/", system.rule_save, name="rule_save"),
    path("system/user/list/", system.user_list, name="user_list"),
    path("system/user/form/", system.user_form, name="user_form"),
    path("system/user/fragment/", system.user_fragment, name="user_fragment"),
    path("system/user/save/", system.user_save, name="user_save"),
    path("system/user/delete/", system.user_delete, name="user_delete"),
    path("system/log/list/", system.log_list, name="log_list"),
    path("system/log/fragment/", system.log_fragment, name="log_fragment"),
    path("system/shift/", system.shift_page, name="shift_page"),
    path("system/shift/settle/", system.shift_settle, name="shift_settle"),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
