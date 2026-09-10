"""
普通订单异步任务：超时未支付自动关单并回补库存。

秒杀订单的超时取消见 apps.seckill.tasks.cancel_seckill_order；普通订单此前缺少
对应能力，此处对称补齐：行锁 + 状态重检 + 回补 Product.stock
（普通订单不走 Redis 库存，仅回补 DB）。
"""
import logging

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.products.models import Product
from apps.orders.models import Order
from utils.celery_beat import single_beat_instance

logger = logging.getLogger(__name__)


@shared_task
def cancel_normal_order_timeout(order_id: int):
    """超时未支付的普通订单：回补库存并置为超时取消。"""
    try:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=order_id)
            if order.status != Order.StatusChoices.PENDING:
                return {'status': 'skipped', 'reason': order.status}
            order.status = Order.StatusChoices.CANCELLED_TIMEOUT
            order.save(update_fields=['status', 'updated_at'])
            if order.product_id:
                Product.objects.filter(pk=order.product_id).update(
                    stock=F('stock') + order.quantity
                )
        logger.info(f'普通订单 {order.order_no} 超时关闭，库存已回补')
        return {'status': 'cancelled', 'order_no': order.order_no}
    except Order.DoesNotExist:
        return {'status': 'not_found'}
    except Exception as e:
        logger.error(f'普通订单超时关闭失败 {order_id}: {e}')
        raise


@shared_task
@single_beat_instance(ttl=120)
def scan_expired_normal_orders():
    """扫描超时未支付普通订单并逐个派发关单任务（beat 每分钟执行）。"""
    timeout = int(getattr(settings, 'NORMAL_ORDER_TIMEOUT', 300))
    cutoff = timezone.now() - timezone.timedelta(seconds=timeout)
    expired = Order.objects.filter(
        order_type=Order.OrderType.NORMAL,
        status=Order.StatusChoices.PENDING,
        created_at__lt=cutoff,
    ).values_list('id', flat=True)
    count = 0
    for oid in expired:
        cancel_normal_order_timeout.delay(oid)
        count += 1
    return {'scanned': count}
