# app01/admin.py
"""Django 后台注册：方便直接维护基础数据。"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from app01 import models


@admin.register(models.User)
class SpmsUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("停车业务", {"fields": ("role", "real_name", "phone")}),)
    list_display = ("username", "real_name", "role", "is_active")
    list_filter = ("role", "is_active")


@admin.register(models.Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ("plate_no", "owner", "phone", "car_type", "status", "create_time")
    search_fields = ("plate_no", "owner", "phone")
    list_filter = ("car_type", "status")


@admin.register(models.MonthlyCard)
class MonthlyCardAdmin(admin.ModelAdmin):
    list_display = ("plate_no", "start_date", "end_date", "amount", "status")
    search_fields = ("plate_no",)
    list_filter = ("status",)


@admin.register(models.ParkingRecord)
class ParkingRecordAdmin(admin.ModelAdmin):
    list_display = ("plate_no", "entry_time", "exit_time", "amount", "status", "source")
    search_fields = ("plate_no",)
    list_filter = ("status", "source")


@admin.register(models.BillingRule)
class BillingRuleAdmin(admin.ModelAdmin):
    list_display = ("name", "free_minutes", "unit_minutes", "first_period_price",
                    "extra_hour_price", "daily_cap", "is_active")


@admin.register(models.ParkingLot)
class ParkingLotAdmin(admin.ModelAdmin):
    list_display = ("name", "total_spaces", "address", "is_active")


@admin.register(models.ParkingSpace)
class ParkingSpaceAdmin(admin.ModelAdmin):
    list_display = ("lot", "zone", "code", "status")
    list_filter = ("lot", "status")


@admin.register(models.Anomaly)
class AnomalyAdmin(admin.ModelAdmin):
    list_display = ("plate_no", "anomaly_type", "status", "create_time", "handled_by")
    list_filter = ("anomaly_type", "status")
    search_fields = ("plate_no",)


@admin.register(models.OperationLog)
class OperationLogAdmin(admin.ModelAdmin):
    list_display = ("username", "action", "target", "create_time", "ip")
    list_filter = ("action",)
    search_fields = ("username", "target", "detail")


@admin.register(models.Shift)
class ShiftAdmin(admin.ModelAdmin):
    list_display = ("operator", "start_time", "end_time", "order_count", "amount", "status")
    list_filter = ("status",)
