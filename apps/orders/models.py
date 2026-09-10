"""
订单模型。

统一的 ``Order`` 模型表示每一笔购买。``order_type`` 字段用于区分普通购买与
秒杀（flash-sale）购买，因此秒杀只是订单的一种*状态*，而非独立实体。

- 普通订单：按商品原价购买，同步扣减库存，无 activity 。
- 秒杀订单：在活动窗口期内按秒杀折扣价购买，由 Celery 在 Redis 扣减库存后
  异步创建。
"""
import uuid

from django.db import models
from django.conf import settings

from apps.seckill.models import SeckillActivity
from apps.products.models import Product


class Order(models.Model):
    """
    统一的购买订单。


    ``order_type`` 用于区分普通订单与秒杀订单。
    秒杀订单携带 activity 信息；其幂等键为雪花ID order_no（在入队时生成）。
    普通订单的 activity 字段为 null，
    并接受可选的客户端幂等键（通过 idempotency_key 字段传入），
    该键仅用作 Redis 幂等性防护（seckill:idem_order:{idem_key}）
    它永不持久化到 MySQL，因此重试请求会被去重，而无需在数据库中增加对应列。
    """

    class OrderType(models.TextChoices):
        NORMAL = 'normal', '普通订单'
        SECKILL = 'seckill', '秒杀订单'

    class StatusChoices(models.TextChoices):
        PENDING = 'pending', '待支付'
        PAID = 'paid', '已支付'
        CANCELLED_TIMEOUT = 'cancelled_timeout', '超时取消'
        CANCELLED_USER = 'cancelled_user', '用户取消'
        REFUNDED = 'refunded', '已退款'

    # 订单标识
    order_no = models.CharField(
        max_length=64,
        unique=True,
        verbose_name='订单号',
    )
    # 订单种类：普通购买或秒杀购买。
    # 默认普通订单：任何漏设 order_type 的新建路径都会被安全判为普通订单，
    # 而非误判为秒杀（秒杀路径始终显式设置 SECKILL）。
    order_type = models.CharField(
        max_length=20,
        choices=OrderType.choices,
        default=OrderType.NORMAL,
        verbose_name='订单类型',
    )

    # 关联关系
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='orders',
        verbose_name='用户',
    )
    # 普通订单为 null。
    activity = models.ForeignKey(
        SeckillActivity,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='orders',
        verbose_name='秒杀活动',
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        db_index=False,
        verbose_name='商品',
    )

    # 快照数据（避免商品/活动数据变更后产生问题）
    product_name = models.CharField(max_length=200, default='', verbose_name='商品名称')
    product_image = models.CharField(max_length=500, default='', verbose_name='商品图片')
    # 实际成交单价（普通为原价，秒杀为秒杀价）。
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='成交单价',
    )
    quantity = models.PositiveIntegerField(default=1, verbose_name='数量')
    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='订单金额',
    )

    # 状态
    status = models.CharField(
        max_length=20,
        choices=StatusChoices.choices,
        default=StatusChoices.PENDING,
        verbose_name='订单状态',
    )

    # 库存同步标记：Beat 批量同步库存/销量后置 True，
    # create_order 不再事务内扣库存，由 sync_stock_and_sales 每 5 秒批量处理。
    stock_synced = models.BooleanField(
        default=False,
        verbose_name='库存已同步',
    )

    # 支付（预留接口，待后续接入）
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name='支付时间')
    payment_method = models.CharField(
        max_length=50,
        blank=True,
        default='',
        verbose_name='支付方式',
    )

    # 时间戳
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'seckill_order'
        verbose_name = '订单'
        verbose_name_plural = verbose_name
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'status']),
            models.Index(fields=['activity', 'user']),
            # sync_stock_and_sales 两阶段查询：阶段1 按 stock_synced 扫描，
            # 阶段2 按 (stock_synced, activity_id/product_id) 联合索引聚合。
            models.Index(fields=['stock_synced', 'activity_id'], name='idx_sync_activity'),
            models.Index(fields=['stock_synced', 'product_id'], name='idx_sync_product'),

        ]

    def __str__(self):
        return f"Order {self.order_no} - {self.user.username}"

    def save(self, *args, **kwargs):
        if not self.order_no:
            prefix = 'NO' if self.order_type == self.OrderType.NORMAL else 'SK'
            self.order_no = self.generate_order_no(prefix)
        if not self.total_amount:
            self.total_amount = self.unit_price * self.quantity
        super().save(*args, **kwargs)

    @staticmethod
    def generate_order_no(prefix='SK'):
        """生成无冲突的订单号：<prefix> + 雪花算法 id。"""
        from utils.snowflake import generate_snowflake_id
        return f"{prefix}{generate_snowflake_id()}"

    @property
    def is_payable(self):
        """检查订单是否仍可支付。"""
        return self.status == self.StatusChoices.PENDING
