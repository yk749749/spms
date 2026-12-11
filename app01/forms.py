# app01/forms.py
"""ModelForm 校验层（需求 §3：表单校验用 ModelForm，车牌需符合中国车牌格式）。

所有字段级错误都由 Django 生成，视图只负责转成 {"errors": {...}} 返回给前端。
"""

import os
from datetime import date

from django import forms
from django.core.exceptions import ValidationError

from app01 import models
from app01.utils.plate import is_valid_plate, normalize_plate

PHONE_RE = r"^1[3-9]\d{9}$"
ALLOWED_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


class LoginForm(forms.Form):
    username = forms.CharField(
        max_length=150,
        error_messages={"required": "请输入用户名"},
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "用户名", "autocomplete": "username"}),
    )
    password = forms.CharField(
        error_messages={"required": "请输入密码"},
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "密码", "autocomplete": "current-password"}),
    )
    code = forms.CharField(
        max_length=6,
        error_messages={"required": "请输入验证码"},
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "验证码", "autocomplete": "off"}),
    )


class VehicleForm(forms.ModelForm):
    """车辆档案表单：新增 / 编辑共用。"""

    class Meta:
        model = models.Vehicle
        fields = ["plate_no", "owner", "phone", "car_type", "status", "photo", "remark"]
        widgets = {
            "plate_no": forms.TextInput(attrs={"class": "form-control", "placeholder": "如：川A12345"}),
            "owner": forms.TextInput(attrs={"class": "form-control", "placeholder": "车主姓名"}),
            "phone": forms.TextInput(attrs={"class": "form-control", "placeholder": "11 位手机号"}),
            "car_type": forms.Select(attrs={"class": "form-select"}),
            "status": forms.Select(attrs={"class": "form-select"}),
            "photo": forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/*"}),
            "remark": forms.TextInput(attrs={"class": "form-control", "placeholder": "选填"}),
        }

    def clean_plate_no(self):
        plate = normalize_plate(self.cleaned_data.get("plate_no"))
        if not is_valid_plate(plate):
            raise ValidationError("车牌号格式不正确（示例：川A12345 / 川AD12345）")
        # 唯一性：编辑时要排除自己
        qs = models.Vehicle.objects.filter(plate_no=plate)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("该车牌已存在车辆档案")
        return plate

    def clean_phone(self):
        phone = (self.cleaned_data.get("phone") or "").strip()
        if not phone:
            raise ValidationError("请填写手机号")
        import re

        if not re.match(PHONE_RE, phone):
            raise ValidationError("手机号格式不正确")
        return phone

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if photo and hasattr(photo, "name"):
            ext = os.path.splitext(photo.name)[1].lower()
            if ext not in ALLOWED_IMAGE_EXT:
                raise ValidationError("仅支持 JPG / PNG / BMP / WEBP 图片")
            if photo.size > 4 * 1024 * 1024:
                raise ValidationError("图片不能超过 4MB")
        return photo


class MonthlyCardForm(forms.ModelForm):
    """月卡表单：到期日期早于生效日期时给字段级错误（需求 §4）。

    额外带一个非模型字段 `owner`（车主姓名）：办卡时顺手把车主姓名补进车辆档案，
    避免“有月卡却查不到车主”。留空表示不改动档案里的车主。
    """

    owner = forms.CharField(
        label="车主姓名",
        required=False,
        max_length=30,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "选填，保存后同步到车辆档案"}),
    )

    class Meta:
        model = models.MonthlyCard
        fields = ["vehicle", "start_date", "end_date", "amount", "status", "remark"]
        widgets = {
            "vehicle": forms.Select(attrs={"class": "form-select"}),
            "start_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "end_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "amount": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "status": forms.Select(attrs={"class": "form-select"}),
            "remark": forms.TextInput(attrs={"class": "form-control", "placeholder": "选填"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vehicle"].queryset = models.Vehicle.objects.filter(status="active").order_by("plate_no")
        # 编辑已有月卡时把当前车主带出来，方便直接改
        if self.instance.pk and self.instance.vehicle_id:
            self.fields["owner"].initial = self.instance.vehicle.owner

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "到期日期不能早于生效日期")
        return cleaned

    def clean_amount(self):
        amount = self.cleaned_data.get("amount")
        if amount is not None and amount < 0:
            raise ValidationError("金额不能为负数")
        return amount


class BillingRuleForm(forms.ModelForm):
    class Meta:
        model = models.BillingRule
        fields = [
            "name", "free_minutes", "unit_minutes", "first_period_minutes",
            "first_period_price", "extra_hour_price", "daily_cap", "is_active",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "free_minutes": forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
            "unit_minutes": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
            "first_period_minutes": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
            "first_period_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "extra_hour_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "daily_cap": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean(self):
        cleaned = super().clean()
        unit = cleaned.get("unit_minutes") or 0
        first = cleaned.get("first_period_minutes") or 0
        if unit and first % unit != 0:
            self.add_error("first_period_minutes", "首段时长必须是计费单位的整数倍")
        return cleaned


class ParkingLotForm(forms.ModelForm):
    class Meta:
        model = models.ParkingLot
        fields = ["name", "total_spaces", "address", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "total_spaces": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
            "address": forms.TextInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class ParkingSpaceForm(forms.ModelForm):
    class Meta:
        model = models.ParkingSpace
        fields = ["lot", "zone", "code", "status"]
        widgets = {
            "lot": forms.Select(attrs={"class": "form-select"}),
            "zone": forms.TextInput(attrs={"class": "form-control", "placeholder": "如 A"}),
            "code": forms.TextInput(attrs={"class": "form-control", "placeholder": "如 001"}),
            "status": forms.Select(attrs={"class": "form-select"}),
        }

    def clean_code(self):
        code = (self.cleaned_data.get("code") or "").strip()
        if not code:
            raise ValidationError("请填写车位编号")
        return code


class ManualExitForm(forms.Form):
    """无入场记录时人工补录：车牌 + 入场时间（需求 §6）。"""

    plate_no = forms.CharField(
        max_length=10,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "如：川A12345"}),
    )
    entry_time = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(attrs={"class": "form-control", "type": "datetime-local"}),
        error_messages={"required": "请选择入场时间", "invalid": "入场时间格式不正确"},
    )
    remark = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "补录原因（选填）"}),
    )

    def clean_plate_no(self):
        plate = normalize_plate(self.cleaned_data.get("plate_no"))
        if not is_valid_plate(plate):
            raise ValidationError("车牌号格式不正确")
        return plate

    def clean_entry_time(self):
        entry_time = self.cleaned_data.get("entry_time")
        from django.utils import timezone

        if entry_time and entry_time > timezone.now():
            raise ValidationError("入场时间不能晚于当前时间")
        return entry_time


class UserForm(forms.ModelForm):
    """系统用户新增 / 编辑；密码留空表示不修改。"""

    password = forms.CharField(
        required=False,
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
        help_text="留空则不修改密码",
    )

    class Meta:
        model = models.User
        fields = ["username", "real_name", "phone", "role", "is_active"]
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "real_name": forms.TextInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.Select(attrs={"class": "form-select"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean_password(self):
        password = self.cleaned_data.get("password") or ""
        if password and len(password) < 6:
            raise ValidationError("密码至少 6 位")
        return password

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get("password")
        if password:
            user.set_password(password)
        elif not user.pk:
            user.set_password("123456")  # 新建未填密码时的初始密码
        if commit:
            user.save()
        return user
