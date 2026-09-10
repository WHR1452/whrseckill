"""
秒杀平台的自定义用户模型。
"""
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """带有秒杀专属字段的扩展用户模型。"""

    phone = models.CharField(
        max_length=20,
        blank=True,
        default='',
        verbose_name='手机号',
        db_index=True,
    )
    avatar = models.ImageField(
        upload_to='avatars/%Y%m/',
        blank=True,
        default='',
        verbose_name='头像',
    )
    # 反欺诈：记录秒杀参与次数
    seckill_count = models.PositiveIntegerField(
        default=0,
        verbose_name='累计秒杀成功次数',
    )
    # 平台钱包余额（用于「平台资金」支付）。
    balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='账户余额',
    )
    # 账户状态
    is_blocked = models.BooleanField(
        default=False,
        verbose_name='是否封禁',
        help_text='封禁用户无法参与秒杀',
    )

    class Meta:
        db_table = 'user'
        verbose_name = '用户'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.username

    @property
    def is_active_for_seckill(self):
        """检查用户是否可以参与秒杀。"""
        return self.is_active and not self.is_blocked


class WalletTransaction(models.Model):
    """用户平台钱包的资金流水记录（充值 / 支付 / 退款）。"""

    class TxType(models.TextChoices):
        RECHARGE = 'recharge', '充值'
        PAYMENT = 'payment', '支付'
        REFUND = 'refund', '退款'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='wallet_transactions',
        verbose_name='用户',
    )
    # 触发本笔流水的订单的可选关联。
    order = models.ForeignKey(
        'orders.Order',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='wallet_transactions',
        verbose_name='关联订单',
    )
    tx_type = models.CharField(
        max_length=20,
        choices=TxType.choices,
        verbose_name='交易类型',
    )
    # 正数表示收入（充值/退款），负数表示支出（支付）。
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name='变动金额',
    )
    # 本次交易后余额的快照。
    balance_after = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name='变动后余额',
    )
    remark = models.CharField(
        max_length=200,
        blank=True,
        default='',
        verbose_name='备注',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'wallet_transaction'
        verbose_name = '资金流水'
        verbose_name_plural = verbose_name
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'created_at']),
        ]

    def __str__(self):
        return f'{self.get_tx_type_display()} {self.amount}'
