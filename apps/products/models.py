"""
商品模型：分类与商品。
"""
from django.db import models


class Category(models.Model):
    """商品分类。"""
    name = models.CharField(max_length=100, verbose_name='分类名称')
    slug = models.SlugField(max_length=100, unique=True, verbose_name='URL标识')
    description = models.TextField(blank=True, default='', verbose_name='描述')
    sort_order = models.IntegerField(default=0, verbose_name='排序')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'product_category'
        verbose_name = '商品分类'
        verbose_name_plural = verbose_name
        ordering = ['sort_order', 'name']

    def __str__(self):
        return self.name


class Product(models.Model):
    """商品模型。"""

    class StatusChoices(models.TextChoices):
        DRAFT = 'draft', '草稿'
        ACTIVE = 'active', '上架'
        INACTIVE = 'inactive', '下架'

    name = models.CharField(max_length=200, verbose_name='商品名称')
    slug = models.SlugField(max_length=200, unique=True, verbose_name='URL标识')
    description = models.TextField(blank=True, default='', verbose_name='商品描述')
    image = models.ImageField(
        upload_to='products/%Y%m/',
        blank=True,
        default='',
        verbose_name='商品图片',
    )
    original_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='原价',
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='products',
        verbose_name='分类',
    )
    status = models.CharField(
        max_length=20,
        choices=StatusChoices.choices,
        default=StatusChoices.DRAFT,
        verbose_name='状态',
    )
    stock = models.PositiveIntegerField(default=0, verbose_name='库存')
    sales_count = models.PositiveIntegerField(default=0, verbose_name='销量')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'product'
        verbose_name = '商品'
        verbose_name_plural = verbose_name
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['category', 'status']),
        ]

    def __str__(self):
        return self.name
