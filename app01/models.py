# app01/models.py
"""智慧停车管理系统数据模型。

按需求文档 §四 的 7 张核心表实现，并补充车位、班次两张扩展表：
Vehicle / MonthlyCard / ParkingRecord / BillingRule / ParkingLot / Anomaly / OperationLog
+ ParkingSpace（车位级管理） / Shift（交接班）

约定：
- 金额统一 Decimal，避免浮点误差；
- 时间统一 timezone.now() 写入，模板里用 date 过滤器格式化；
- 状态字段全部用 choices，展示时统一走 get_xxx_display()，不在模板里写 if-else 映射。
"""

from datetime import date, timedelta

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


# ----------------------------------------------------------------------------
# 用户
# ----------------------------------------------------------------------------
class User(AbstractUser):
    """系统用户：管理员 / 收费员。"""

    ROLE_CHOICES = (
        ("admin", "管理员"),
        ("cashier", "收费员"),
    )

    role = models.CharField("角色", max_length=20, choices=ROLE_CHOICES, default="cashier")
    real_name = models.CharField("姓名", max_length=30, blank=True, default="")
    phone = models.CharField("手机号", max_length=11, blank=True, default="")

    class Meta:
        verbose_name = "用户"
        verbose_name_plural = "用户"
        ordering = ["id"]

    def __str__(self):
        return self.real_name or self.username

    @property
    def is_admin_role(self):
        """是否管理员（超级用户天然拥有管理员权限）。"""
        return self.is_superuser or self.role == "admin"

    @property
    def display_name(self):
        return self.real_name or self.username


# ----------------------------------------------------------------------------
# 车场
# ----------------------------------------------------------------------------
class ParkingLot(models.Model):
    """停车场基础信息：总车位决定“车位已满”的判定。"""

    name = models.CharField("车场名称", max_length=50, default="校园中心停车场")
    total_spaces = models.PositiveIntegerField("总车位", default=100)
    address = models.CharField("地址", max_length=120, blank=True, default="")
    is_active = models.BooleanField("启用", default=True)
    create_time = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "停车场"
        verbose_name_plural = "停车场"
        ordering = ["id"]

    def __str__(self):
        return self.name

    @classmethod
    def current(cls):
        """当前启用车场；未配置时返回 None，由调用方给默认值。"""
        return cls.objects.filter(is_active=True).order_by("id").first()


# ----------------------------------------------------------------------------
# 车辆档案
# ----------------------------------------------------------------------------
class Vehicle(models.Model):
    """车辆档案：车牌号唯一。"""

    CAR_TYPES = (
        ("small", "小型车"),
        ("large", "大型车"),
        ("new_energy", "新能源"),
        ("other", "其它"),
    )
    STATUS_CHOICES = (
        ("active", "正常"),
        ("disabled", "停用"),
    )

    plate_no = models.CharField("车牌号", max_length=10, unique=True, db_index=True)
    owner = models.CharField("车主", max_length=30)
    phone = models.CharField("手机号", max_length=11)
    car_type = models.CharField("车型", max_length=20, choices=CAR_TYPES, default="small")
    photo = models.ImageField("车辆照片", upload_to="vehicle/%Y%m%d", blank=True, null=True)
    status = models.CharField("状态", max_length=10, choices=STATUS_CHOICES, default="active")
    remark = models.CharField("备注", max_length=120, blank=True, default="")
    create_time = models.DateTimeField("建档时间", auto_now_add=True)
    update_time = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "车辆"
        verbose_name_plural = "车辆"
        ordering = ["-id"]

    def __str__(self):
        return self.plate_no

    def valid_card(self, on_date=None):
        """返回当天有效的月卡（没有则 None）。"""
        on_date = on_date or date.today()
        return (
            MonthlyCard.objects.filter(
                vehicle=self,
                status="active",
                start_date__lte=on_date,
                end_date__gte=on_date,
            )
            .order_by("-end_date")
            .first()
        )

    @property
    def has_valid_card(self):
        return self.valid_card() is not None


# ----------------------------------------------------------------------------
# 月卡
# ----------------------------------------------------------------------------
class MonthlyCard(models.Model):
    """月卡：与车辆一对一多次（历史卡保留），有效期按自然日。"""

    STATUS_CHOICES = (
        ("active", "生效中"),
        ("expired", "已到期"),
        ("disabled", "已停用"),
    )

    vehicle = models.ForeignKey(
        Vehicle, verbose_name="车辆", on_delete=models.CASCADE, related_name="cards"
    )
    plate_no = models.CharField("车牌号", max_length=10, db_index=True)
    start_date = models.DateField("生效日期")
    end_date = models.DateField("到期日期")
    amount = models.DecimalField("金额(元)", max_digits=10, decimal_places=2, default=0)
    status = models.CharField("状态", max_length=10, choices=STATUS_CHOICES, default="active")
    remark = models.CharField("备注", max_length=120, blank=True, default="")
    created_by = models.ForeignKey(
        User, verbose_name="经办人", on_delete=models.SET_NULL, null=True, blank=True
    )
    create_time = models.DateTimeField("办理时间", auto_now_add=True)

    class Meta:
        verbose_name = "月卡"
        verbose_name_plural = "月卡"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.plate_no} {self.start_date}~{self.end_date}"

    def save(self, *args, **kwargs):
        # 车牌冗余保存一份：导出/查询时不必每行再 join 车辆表
        if self.vehicle_id and not self.plate_no:
            self.plate_no = self.vehicle.plate_no
        super().save(*args, **kwargs)

    @property
    def is_valid(self):
        """是否在有效期内（状态 + 日期双重判断）。"""
        today = date.today()
        return self.status == "active" and self.start_date <= today <= self.end_date

    @property
    def days_left(self):
        return (self.end_date - date.today()).days

    @property
    def is_expiring(self):
        """临近到期（7 天内）提醒。"""
        return self.status == "active" and 0 <= self.days_left <= 7


# ----------------------------------------------------------------------------
# 计费规则
# ----------------------------------------------------------------------------
class BillingRule(models.Model):
    """计费规则（单条启用）。

    需求 §6：免费 15 分钟；首小时 5 元；之后 2 元/小时；
    按 15 分钟向上取整；单日封顶 30 元；跨天按自然日分别计算。
    """

    name = models.CharField("规则名称", max_length=50, default="默认计费规则")
    free_minutes = models.PositiveIntegerField("免费时长(分钟)", default=15)
    unit_minutes = models.PositiveIntegerField("计费单位(分钟)", default=15)
    first_period_minutes = models.PositiveIntegerField("首段时长(分钟)", default=60)
    first_period_price = models.DecimalField("首段单价(元)", max_digits=8, decimal_places=2, default=5)
    extra_hour_price = models.DecimalField("后续单价(元/小时)", max_digits=8, decimal_places=2, default=2)
    daily_cap = models.DecimalField("单日封顶(元)", max_digits=8, decimal_places=2, default=30)
    is_active = models.BooleanField("启用", default=True)
    update_time = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "计费规则"
        verbose_name_plural = "计费规则"
        ordering = ["-is_active", "id"]

    def __str__(self):
        return self.name

    @classmethod
    def current(cls):
        """取当前生效规则；没有配置时返回一个内存对象（不落库），保证系统可用。"""
        obj = cls.objects.filter(is_active=True).order_by("id").first()
        if obj:
            return obj
        from django.conf import settings

        return cls(**settings.DEFAULT_BILLING_RULE)


# ----------------------------------------------------------------------------
# 车位（扩展：车位级管理）
# ----------------------------------------------------------------------------
class ParkingSpace(models.Model):
    """车位：编号 + 占用状态，用于可视化车位图。"""

    STATUS_CHOICES = (
        ("free", "空闲"),
        ("occupied", "占用"),
        ("disabled", "停用"),
    )

    lot = models.ForeignKey(
        ParkingLot, verbose_name="所属车场", on_delete=models.CASCADE, related_name="spaces"
    )
    code = models.CharField("车位编号", max_length=20)
    zone = models.CharField("区域", max_length=20, blank=True, default="A")
    status = models.CharField("状态", max_length=10, choices=STATUS_CHOICES, default="free")
    current_record = models.ForeignKey(
        "ParkingRecord",
        verbose_name="当前记录",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        verbose_name = "车位"
        verbose_name_plural = "车位"
        ordering = ["zone", "code"]
        unique_together = ("lot", "zone", "code")

    def __str__(self):
        return f"{self.zone}区-{self.code}"


# ----------------------------------------------------------------------------
# 停车记录
# ----------------------------------------------------------------------------
class ParkingRecord(models.Model):
    """停车记录：一次进出一行，双抓拍图 + 计费明细 + 操作员。"""

    STATUS_CHOICES = (
        ("in", "在场"),
        ("paid", "已收费"),
        ("free", "免费"),
        ("card", "月卡"),
        ("abnormal", "异常"),
        ("void", "已作废"),
    )
    SOURCE_CHOICES = (
        ("auto", "自动识别"),
        ("manual", "人工录入"),
    )

    plate_no = models.CharField("车牌号", max_length=10, db_index=True)
    vehicle = models.ForeignKey(
        Vehicle, verbose_name="车辆档案", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="records",
    )
    monthly_card = models.ForeignKey(
        MonthlyCard, verbose_name="月卡", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="records",
    )
    space = models.ForeignKey(
        ParkingSpace, verbose_name="车位", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="records",
    )

    entry_time = models.DateTimeField("入场时间", db_index=True)
    exit_time = models.DateTimeField("出场时间", null=True, blank=True)
    duration_minutes = models.PositiveIntegerField("停车时长(分钟)", default=0)
    amount = models.DecimalField("应收金额(元)", max_digits=10, decimal_places=2, default=0)
    billing_detail = models.TextField("计费明细", blank=True, default="")

    status = models.CharField("状态", max_length=10, choices=STATUS_CHOICES, default="in", db_index=True)
    source = models.CharField("来源", max_length=10, choices=SOURCE_CHOICES, default="auto")

    entry_image = models.ImageField("入场抓拍", upload_to="captures/%Y%m%d", blank=True, null=True)
    exit_image = models.ImageField("出场抓拍", upload_to="captures/%Y%m%d", blank=True, null=True)
    entry_confidence = models.FloatField("入场置信度", null=True, blank=True)
    exit_confidence = models.FloatField("出场置信度", null=True, blank=True)

    entry_operator = models.ForeignKey(
        User, verbose_name="入场操作员", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="entry_records",
    )
    operator = models.ForeignKey(
        User, verbose_name="出场操作员", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="exit_records",
    )
    remark = models.CharField("备注", max_length=120, blank=True, default="")
    create_time = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "停车记录"
        verbose_name_plural = "停车记录"
        ordering = ["-entry_time", "-id"]
        indexes = [
            models.Index(fields=["plate_no", "status"]),
            models.Index(fields=["entry_time"]),
        ]

    def __str__(self):
        return f"{self.plate_no} {self.entry_time:%Y-%m-%d %H:%M}"

    @property
    def is_open(self):
        """是否仍在场（未结束）。"""
        return self.status == "in" and self.exit_time is None

    @property
    def current_duration_minutes(self):
        """在场车辆的实时时长（用于列表展示）。"""
        end = self.exit_time or timezone.now()
        return max(0, int((end - self.entry_time).total_seconds() // 60))

    @property
    def duration_text(self):
        minutes = self.duration_minutes or self.current_duration_minutes
        return "%d小时%d分" % (minutes // 60, minutes % 60)

    @classmethod
    def open_record(cls, plate_no):
        """查该车牌尚未结束的记录（同车牌正常只会有一条）。"""
        return cls.objects.filter(plate_no=plate_no, status="in").order_by("-entry_time").first()


# ----------------------------------------------------------------------------
# 异常台账
# ----------------------------------------------------------------------------
class Anomaly(models.Model):
    """异常：无入场记录、重复入场、超时未出场、识别低置信、车位已满。"""

    TYPE_CHOICES = (
        ("no_entry", "无入场记录"),
        ("duplicate_entry", "重复入场"),
        ("overtime", "超时未出场"),
        ("low_confidence", "识别低置信"),
        ("lot_full", "车位已满"),
        ("other", "其它"),
    )
    STATUS_CHOICES = (
        ("unhandled", "待处理"),
        ("handled", "已处理"),
    )

    record = models.ForeignKey(
        ParkingRecord, verbose_name="关联记录", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="anomalies",
    )
    plate_no = models.CharField("车牌号", max_length=10, blank=True, default="", db_index=True)
    anomaly_type = models.CharField("异常类型", max_length=20, choices=TYPE_CHOICES, db_index=True)
    description = models.CharField("说明", max_length=200, blank=True, default="")
    status = models.CharField("处理状态", max_length=10, choices=STATUS_CHOICES, default="unhandled", db_index=True)
    handled_by = models.ForeignKey(
        User, verbose_name="处理人", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="handled_anomalies",
    )
    handled_at = models.DateTimeField("处理时间", null=True, blank=True)
    handle_note = models.CharField("处理备注", max_length=200, blank=True, default="")
    create_time = models.DateTimeField("发生时间", auto_now_add=True)

    class Meta:
        verbose_name = "异常"
        verbose_name_plural = "异常"
        ordering = ["-create_time", "-id"]

    def __str__(self):
        return f"{self.get_anomaly_type_display()} {self.plate_no}"


# ----------------------------------------------------------------------------
# 操作日志
# ----------------------------------------------------------------------------
class OperationLog(models.Model):
    """操作日志：补录、改价、作废、导入、配置变更等留痕。"""

    operator = models.ForeignKey(
        User, verbose_name="操作人", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="operation_logs",
    )
    username = models.CharField("操作人账号", max_length=50, blank=True, default="")
    action = models.CharField("动作", max_length=50)
    target = models.CharField("对象", max_length=120, blank=True, default="")
    detail = models.CharField("明细", max_length=300, blank=True, default="")
    ip = models.GenericIPAddressField("IP", null=True, blank=True)
    create_time = models.DateTimeField("时间", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "操作日志"
        verbose_name_plural = "操作日志"
        ordering = ["-create_time", "-id"]

    def __str__(self):
        return f"{self.username} {self.action} {self.target}"


# ----------------------------------------------------------------------------
# 交接班（扩展）
# ----------------------------------------------------------------------------
class Shift(models.Model):
    """交接班记录：按收费员统计一段时间内的收费笔数与金额。"""

    status_choices = (
        ("open", "进行中"),
        ("closed", "已交接"),
    )

    operator = models.ForeignKey(User, verbose_name="收费员", on_delete=models.CASCADE, related_name="shifts")
    start_time = models.DateTimeField("开始时间")
    end_time = models.DateTimeField("结束时间", null=True, blank=True)
    order_count = models.PositiveIntegerField("收费笔数", default=0)
    amount = models.DecimalField("收费金额(元)", max_digits=10, decimal_places=2, default=0)
    status = models.CharField("状态", max_length=10, choices=status_choices, default="open")
    remark = models.CharField("备注", max_length=120, blank=True, default="")
    create_time = models.DateTimeField("生成时间", auto_now_add=True)

    class Meta:
        verbose_name = "交接班"
        verbose_name_plural = "交接班"
        ordering = ["-create_time", "-id"]

    def __str__(self):
        return f"{self.operator} {self.start_time:%m-%d %H:%M}~"


def tomorrow():
    """工具函数：明天（月卡提醒等处复用）。"""
    return date.today() + timedelta(days=1)
