"""
购物车模型。

设计目标：支持「未登录也能加购，登录后自动合并」。

- ``Cart``：一个购物车归属「用户」或「访客令牌」二选一。
  - 已登录：``user`` 有值，``guest_token`` 为空。
  - 未登录：``user`` 为空，``guest_token`` 为前端生成的 UUID（存于 localStorage）。
- ``CartItem``：购物车明细，同一购物车内「商品唯一」(unique_together)。

合并逻辑见 views.CartMergeView：登录后把访客购物车的明细并入当前用户购物车
（同商品数量累加），随后删除访客购物车。
"""
from django.conf import settings
from django.db import models


class Cart(models.Model):
    """购物车：归属用户或访客令牌。"""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='cart',
        verbose_name='用户',
    )
    # 访客令牌：未登录用户的身份标识（前端 localStorage 持久化，请求带 X-Guest-Token 头）。
    # 与 user 互斥：有 user 即为登录购物车，否则按 guest_token 定位匿名购物车。
    guest_token = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        db_index=True,
        verbose_name='访客令牌',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'cart'
        verbose_name = '购物车'
        verbose_name_plural = verbose_name

    def __str__(self):
        if self.user_id:
            return f'购物车#{self.pk} 用户={self.user_id}'
        return f'购物车#{self.pk} 访客={self.guest_token}'


class CartItem(models.Model):
    """购物车明细：商品 + 数量 + 是否选中。"""

    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='购物车',
    )
    # 直接依赖商品（按原价结算），不绑定秒杀活动——秒杀走「立即秒杀」直购链路。
    product = models.ForeignKey(
        'products.Product',
        on_delete=models.CASCADE,
        related_name='cart_items',
        verbose_name='商品',
    )
    quantity = models.PositiveIntegerField(default=1, verbose_name='数量')
    # 是否参与结算（购物车页可勾选）。
    selected = models.BooleanField(default=True, verbose_name='是否选中')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'cart_item'
        verbose_name = '购物车明细'
        verbose_name_plural = verbose_name
        # 同一购物车内商品唯一：重复添加只增加数量，不新增行。
        unique_together = ('cart', 'product')
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.product_id} x{self.quantity}'
