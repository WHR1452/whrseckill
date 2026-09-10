"""
秒杀活动模型。
"""
from django.db import models
from django.utils import timezone

from apps.products.models import Product


class SeckillActivity(models.Model):
    """
    秒杀（限时抢购）活动。
    将一个商品与限时折扣价及库存关联起来。
    """

    class StatusChoices(models.TextChoices):
        DRAFT = 'draft', '草稿'
        PUBLISHED = 'published', '已发布'
        IN_PROGRESS = 'in_progress', '进行中'
        ENDED = 'ended', '已结束'
        CANCELLED = 'cancelled', '已取消'

    title = models.CharField(max_length=200, verbose_name='活动标题')
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='seckill_activities',
        verbose_name='秒杀商品',
    )
    seckill_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='秒杀价',
    )
    total_stock = models.PositiveIntegerField(verbose_name='秒杀总库存')
    available_stock = models.PositiveIntegerField(verbose_name='剩余库存')
    stock_version = models.PositiveIntegerField(
        default=0,
        verbose_name='库存版本',
        help_text='预热乐观锁版本号：DB 每次调整库存自增，Redis 仅接受更高版本的预热覆盖，'
                  '防止旧数据覆盖新数据（如 Redis 重启后陈旧预热覆盖最新库存）。',
    )
    start_time = models.DateTimeField(verbose_name='开始时间')
    end_time = models.DateTimeField(verbose_name='结束时间')
    limit_per_user = models.PositiveIntegerField(
        default=1,
        verbose_name='每人限购',
        help_text='每个用户限购数量',
    )
    status = models.CharField(
        max_length=20,
        choices=StatusChoices.choices,
        default=StatusChoices.DRAFT,
        verbose_name='状态',
    )
    description = models.TextField(blank=True, default='', verbose_name='活动描述')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'seckill_activity'
        verbose_name = '秒杀活动'
        verbose_name_plural = verbose_name
        ordering = ['-start_time']
        indexes = [
            models.Index(fields=['status', 'start_time']),
            models.Index(fields=['start_time', 'end_time']),
        ]

    def __str__(self):
        return f"{self.title} - {self.product.name}"

    @property
    def is_active(self):
        """检查活动是否正在进行（可抢购）。"""
        now = timezone.now()
        return (
            self.status in (
                self.StatusChoices.PUBLISHED,
                self.StatusChoices.IN_PROGRESS,
            )
            and self.start_time <= now <= self.end_time
            and self.available_stock > 0
        )

    @property
    def original_price(self):
        return self.product.original_price

    @property
    def discount(self):
        """折扣百分比。"""
        if self.product.original_price > 0:
            return round(
                (1 - self.seckill_price / self.product.original_price) * 100, 1
            )
        return 0
