"""
秒杀相关 Celery 任务。

建单流程已改为 Redis Stream（消费组）投递，保证至少一次消费的可靠性，
替代了原先轮询列表的方式（可能丢消息且所有操作串行在行锁之后）。
"""
import json
import logging
import os
import time

from celery import shared_task, signals
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F, Count

from utils.celery_beat import single_beat_instance
from utils.alerts import alert
from utils.metrics import (
    inc_seckill_order,
    inc_stock_drift,
    inc_stock_compensated,
)

logger = logging.getLogger(__name__)

# celery 没有 gunicorn 式的 post_fork 钩子：每个 prefork 子进程在 init 时从 Redis 注册表
# 领取全局唯一 worker_id 并重建雪花生成器，否则 32 个子进程全继承 SNOWFLAKE_WORKER_ID=2
# （或默认 1）→ 同毫秒同 sequence 生成字节级相同的 SK 订单号 → 撞唯一键。
import utils.snowflake as sf


@signals.worker_process_init.connect
def _init_celery_worker_snowflake(sender, **kwargs):
    logical = sf.allocate_worker_id()
    sf.rebuild_generator(logical)
    sf.start_heartbeat(logical)
    logger.info("[celery] worker_process_init 分配 logical_id=%s", logical)

# 一条流消息在「永久失败」前允许的最大处理尝试次数。每次被 xautoclaim 重新投递
# 算一次；达到阈值仍无法建单则回补 Redis 库存并 ACK 丢弃，避免库存被永久锁死。
STREAM_FAIL_THRESHOLD = 5


def create_order(order_no: str, activity_id: int, user_id: int):
    """
    幂等建单核心逻辑。Celery 任务和 Stream 消费者共用，
    保证「一个 order_no → 至多一笔订单」。

    事务内只做 3 步：幂等检查 → 查活动+商品 → INSERT Order(stock_synced=False)。
    库存扣减和销量更新由 sync_stock_and_sales Beat 任务每 5 秒批量处理，
    彻底消除事务内的行锁竞争（seckill_activity / product 行不再被逐单锁定）。

    Returns:
        Order 实例；若该请求已被补偿（库存漂移，库存已回补），返回 None，
        调用方应直接 ACK。
    """
    from apps.seckill.models import SeckillActivity
    from apps.orders.models import Order
    from apps.seckill.services import SeckillService

    service = SeckillService()
    restored_key = f'seckill:restored:{order_no}'

    # 该 order_no 已补偿（库存漂移），无需处理。
    if service.conn.exists(restored_key):
        return None

    existing = Order.objects.filter(order_no=order_no).first()
    if existing:
        return existing

    order = None
    try:
        with transaction.atomic():
            activity = SeckillActivity.objects.select_related('product').get(pk=activity_id)

            # 不再在事务内扣 DB 库存（步骤③）和加销量（步骤⑤），
            # 仅 INSERT 订单，stock_synced=False 标记待批量同步。
            order = Order.objects.create(
                order_no=order_no,
                user_id=user_id,
                order_type=Order.OrderType.SECKILL,
                activity=activity,
                product=activity.product,
                product_name=activity.product.name,
                product_image=activity.product.image.name if activity.product.image else '',
                unit_price=activity.seckill_price,
                status=Order.StatusChoices.PENDING,
                stock_synced=False,
            )
            inc_seckill_order()

    except IntegrityError:
        # order_no 唯一键冲突：xautoclaim 超时重投（首投消费者 60s 未 ACK 被
        # 另一消费者认领）竞态，另一进程已建成订单。order 保持 None，
        # 下方按成功重查返回，不计入流失败、不触发库存补偿（杜绝超卖）。
        order = None

    if order is None:
        # IntegrityError 分支：重查已建订单，按成功返回；若仍无（极端异常），
        # 抛错交由上层 _process_stream_batch 计失败/补偿。
        exist = Order.objects.filter(order_no=order_no).first()
        if exist:
            return exist
        raise RuntimeError(
            f"create_order 冲突回滚后仍无订单: {order_no}"
        )

    return order


def restore_stock(activity_id: int, user_id: int):
    """
    回补 DB 库存（F()）。Redis 计数回补由调用方在事务外执行（避免事务内网络 IO）。

    被 cancel_seckill_order 与 OrderCancelView 共用，保证两条取消路径一致。
    """
    from apps.seckill.models import SeckillActivity

    SeckillActivity.objects.filter(pk=activity_id).update(
        available_stock=F('available_stock') + 1
    )


def _cache_order_result(order):
    """将建单结果写入 Redis 缓存，前端短轮询 GET 直接读取。"""
    from apps.seckill.services import SeckillService
    SeckillService().set_result(
        order_no=order.order_no,
        status='completed',
        order_status=order.status,
        stock_synced=order.stock_synced,
    )


def _schedule_timeout(order):
    """为待支付订单调度超时自动取消任务。"""
    cancel_seckill_order.apply_async(
        args=[order.pk],
        countdown=settings.SECKILL_ORDER_TIMEOUT,
    )


def _compensate_failed_request(order_no: str, activity_id: int, user_id: int):
    """
    一条请求「永远无法建单」时补偿其 Redis 扣减，避免库存被永久锁死。

    幂等：复用 create_order 中的 ``seckill:restored:{order_no}`` 守卫，
    重复调用不会重复回补。仅当订单确实未被创建时才应调用
    （create_order 抛异常或返回 None 的漂移场景）。
    """
    from apps.seckill.services import SeckillService

    service = SeckillService()
    restored_key = f'seckill:restored:{order_no}'
    if service.conn.exists(restored_key):
        return  # 已补偿（库存漂移或此前已回补），直接返回，防止双回补
    service.restore_deduct(activity_id, user_id)
    service.conn.set(restored_key, '1', ex=86400)
    logger.critical(
        f"失败请求已补偿 {order_no}: Redis 库存已回补 "
        f"(activity={activity_id}, user={user_id})"
    )
    alert('critical', 'stock_compensated',
          f'order={order_no} activity={activity_id} user={user_id}')
    inc_stock_compensated()


def _record_stream_failure(service, entry_id, order_no, activity_id, user_id, exc):
    """
    流消息建单反复失败的有界重试处理：累计失败次数，达到阈值则回补 Redis
    库存并 ACK 丢弃；未达阈值保持未 ACK，交由 xautoclaim 重新投递重试。
    """
    logger.error(f"Stream 消息处理失败 (order={order_no}): {exc}")
    fail_key = f'seckill:fail:{order_no}'
    try:
        fails = service.conn.incr(fail_key)
        if fails == 1:
            service.conn.expire(fail_key, 3600)
    except Exception:
        fails = 0  # Redis 不可用时保守处理：交给下一次重投

    if fails >= STREAM_FAIL_THRESHOLD:
        # 永久失败：回补库存并 ACK 丢弃，解除对 Redis 库存的占用。
        _compensate_failed_request(order_no, activity_id, user_id)
        service.ack_message(entry_id)
        logger.critical(
            f"建单永久失败 (order={order_no})，已重试 {fails} 次；"
            f"库存已回补，消息已丢弃"
        )
    # 未到阈值：保持未 ACK，xautoclaim 在 60s 后重新投递重试。


def _process_stream_batch(service, entries):
    """
    批量处理流消息，核心优化：N 次独立 INSERT → 1 次 bulk_create。

    三阶段：
      阶段 A（预检，无 DB 写入）：
        - 解析 entries，过滤畸形消息
        - 批量幂等检查：1 次 SELECT 查出已存在的订单
        - 批量查活动+商品：1 次 SELECT 覆盖所有 activity_id
      阶段 B（批量写入，单事务）：
        - Order.objects.bulk_create() 一次 INSERT 全部订单
      阶段 C（后置，无 DB 写入）：
        - 逐单缓存建单结果到 Redis + 调度超时取消
    """
    from apps.seckill.models import SeckillActivity
    from apps.orders.models import Order

    if not entries:
        return 0

    processed = 0

    # ── 阶段 A: 预检（无 DB 写入）──

    # A1. 解析 entries，过滤畸形消息
    valid_entries = []  # [(entry_id, order_no, activity_id, user_id), ...]
    for entry_id, fields in entries:
        order_no = fields.get('order_no')
        if not order_no:
            logger.error(f"Stream 消息缺少 order_no: {entry_id}")
            service.ack_message(entry_id)
            processed += 1
            continue
        valid_entries.append((
            entry_id,
            order_no,
            int(fields.get('activity_id')),
            int(fields.get('user_id')),
        ))

    if not valid_entries:
        return processed

    # A2. 批量幂等检查：1 次 SELECT 查出所有已存在的订单
    order_nos = [e[1] for e in valid_entries]
    existing_orders = {
        o.order_no: o
        for o in Order.objects.filter(order_no__in=order_nos)
    }

    # A3. 过滤已补偿订单（restored_key 存在 = 库存漂移已回补）
    restored_keys = service.conn.mget(
        [f'seckill:restored:{e[1]}' for e in valid_entries]
    )

    # A4. 筛出待建订单，批量查活动+商品
    to_create = []  # [(entry_id, order_no, activity_id, user_id), ...]
    for i, (entry_id, order_no, activity_id, user_id) in enumerate(valid_entries):
        if order_no in existing_orders:
            # 已存在：推送结果（幂等重查）并 ACK
            order = existing_orders[order_no]
            try:
                _cache_order_result(order)
                _schedule_timeout(order)
            except Exception:
                pass
            service.ack_message(entry_id)
            processed += 1
            continue

        if restored_keys[i]:
            # 已补偿：直接 ACK
            service.ack_message(entry_id)
            processed += 1
            continue

        to_create.append((entry_id, order_no, activity_id, user_id))

    if not to_create:
        return processed

    # A5. 批量查活动+商品（1 次 SELECT 替代 N 次）
    activity_ids = list({e[2] for e in to_create})
    activities = {
        a.pk: a
        for a in SeckillActivity.objects.select_related('product').filter(pk__in=activity_ids)
    }

    # ── 阶段 B: 批量写入（单事务）──

    order_objects = []
    order_entry_map = {}  # order_no -> entry_id（用于 阶段 C 关联）

    for entry_id, order_no, activity_id, user_id in to_create:
        activity = activities.get(activity_id)
        if not activity:
            # 活动不存在：记录失败并跳过
            _record_stream_failure(
                service, entry_id, order_no, activity_id, user_id,
                RuntimeError(f"Activity {activity_id} not found"),
            )
            processed += 1
            continue

        order = Order(
            order_no=order_no,
            user_id=user_id,
            order_type=Order.OrderType.SECKILL,
            activity=activity,
            product=activity.product,
            product_name=activity.product.name,
            product_image=activity.product.image.name if activity.product.image else '',
            unit_price=activity.seckill_price,
            status=Order.StatusChoices.PENDING,
            stock_synced=False,
        )
        order_objects.append(order)
        order_entry_map[order_no] = (entry_id, activity_id, user_id)

    if not order_objects:
        return processed

    # 单次 bulk_create：N 个订单 = 1 次 TCP 往返 + 1 次事务
    try:
        created = Order.objects.bulk_create(order_objects, ignore_conflicts=True)
    except Exception as e:
        # 批量写入整体失败：所有订单计失败
        for entry_id, order_no, activity_id, user_id in to_create:
            _record_stream_failure(
                service, entry_id, order_no, activity_id, user_id, e
            )
            processed += 1
        return processed

    # bulk_create(ignore_conflicts=True) 在 MySQL 下不返回 pk，
    # 需重查已成功的订单。
    created_nos = {o.order_no for o in order_objects}
    if not created or not created[0].pk:
        # MySQL ignore_conflicts 不回填 pk，重查确认
        created_orders = {
            o.order_no: o
            for o in Order.objects.filter(order_no__in=created_nos)
        }
    else:
        created_orders = {o.order_no: o for o in created}

    # 检测唯一键冲突（部分成功）
    conflict_nos = created_nos - set(created_orders.keys())
    for order_no in conflict_nos:
        # 冲突 = 另一消费者已建，重查返回
        entry_id, activity_id, user_id = order_entry_map[order_no]
        exist = Order.objects.filter(order_no=order_no).first()
        if exist:
            created_orders[order_no] = exist
        else:
            _record_stream_failure(
                service, entry_id, order_no, activity_id, user_id,
                RuntimeError(f"bulk_create 冲突后重查无订单: {order_no}"),
            )
            processed += 1

    # 统计成功建单数
    for _ in created_orders:
        inc_seckill_order()

    # ── 阶段 C: 后置处理（缓存结果 + 调度超时）──

    for order_no, order in created_orders.items():
        entry_id, activity_id, user_id = order_entry_map[order_no]
        try:
            _cache_order_result(order)
            _schedule_timeout(order)
            service.ack_message(entry_id)
            processed += 1
        except Exception as e:
            logger.error(
                f"订单已建但结果缓存写入失败 (order={order_no}): {e}; "
                f"将通过 pending 重试点重试"
            )

    return processed


@shared_task
def cancel_seckill_order(order_id: int):
    """
    超时未支付的秒杀订单取消。
    同时回补 DB（原子 F()）和 Redis 库存。

    库存扣减已改为 sync_stock_and_sales 批量异步处理，取消时需判断：
      - stock_synced=True：sync 已扣 DB 库存 → 需要回补
      - stock_synced=False：sync 尚未处理 → DB 库存从未扣减 → 跳过回补
    Redis 回补不变（Redis 是前端库存源头，下单时已扣，取消时必须归还）。

    Redis 回补可靠性：事务外尝试 restore_deduct，成功则从 seckill:restore_pending
    集合移除；失败则 SADD 加入待回补集合 + 派 retry_redis_restore 异步重试。
    """
    from apps.orders.models import Order
    from apps.seckill.services import SeckillService

    try:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=order_id)

            if order.status != Order.StatusChoices.PENDING:
                return {'status': 'skipped', 'reason': f'Order is {order.status}'}

            order.status = Order.StatusChoices.CANCELLED_TIMEOUT
            order.save(update_fields=['status'])

            # 仅当 sync 已扣 DB 库存时才回补；未同步则 DB 从未扣减，跳过。
            if order.stock_synced:
                restore_stock(order.activity_id, order.user_id)

        # 事务外回补 Redis 库存（避免事务内网络 IO）。
        # restore_limit=False：永久限额 —— 取消不恢复购买权，仅归还库存与已售。
        service = SeckillService()
        try:
            service.restore_deduct_with_tracking(
                order.pk, order.activity_id, order.user_id
            )
        except Exception as redis_err:
            # Redis 不可用：加入待回补集合 + 派补偿任务异步重试。
            try:
                service.mark_restore_pending(order.pk)
            except Exception:
                pass  # Redis 完全不可用时 SADD 也会失败，依赖 reconcile 兜底
            logger.warning(
                f"Redis restore_deduct 失败 (order={order.order_no}): {redis_err}; "
                f"已派 retry_redis_restore 异步重试"
            )
            retry_redis_restore.delay(order.pk)

        logger.info(f"订单 {order.order_no} 因超时取消")
        return {'status': 'cancelled', 'order_no': order.order_no}

    except Order.DoesNotExist:
        return {'status': 'not_found'}
    except Exception as e:
        logger.error(f"取消订单失败 {order_id}: {e}")
        raise


@shared_task(bind=True, max_retries=10)
def retry_redis_restore(self, order_id: int):
    """
    补偿任务：重试取消订单时失败的 Redis 库存回补。

    触发条件：cancel_seckill_order / OrderCancelView 事务提交后 restore_deduct
    调用失败（Redis 网络超时、连接拒绝等）。order_id 已加入 seckill:restore_pending
    集合，此任务负责重试直至成功或达到最大重试次数。

    幂等：先 SREM 原子认领（claim_restore），再执行 restore_deduct。
    若 claim 返回 0 说明已被 retry_pending_redis_restore 领走，直接跳过。

    指数退避：30s → 1m → 2m → 4m → ... → 最大 1h。
    超过 max_retries 仍失败时，等待 retry_pending_redis_restore 定期扫描兜底。
    """
    from apps.orders.models import Order
    from apps.seckill.services import SeckillService

    service = SeckillService()

    # 原子认领：SREM 返回 0 = 已被其他任务领走
    if not service.claim_restore(order_id):
        return {'status': 'claimed_by_other'}

    try:
        order = Order.objects.get(pk=order_id)
    except Order.DoesNotExist:
        logger.warning(f"retry_redis_restore: order {order_id} 不存在，跳过")
        return {'status': 'not_found'}

    try:
        service.restore_deduct(order.activity_id, order.user_id, restore_limit=False)
        logger.info(
            f"retry_redis_restore 成功: order={order.order_no} "
            f"activity={order.activity_id}"
        )
        return {'status': 'restored'}
    except Exception as exc:
        # 回补失败：放回集合，让下次重试或定期扫描接手
        try:
            service.mark_restore_pending(order.pk)
        except Exception:
            pass
        # 指数退避：30s * 2^retry，上限 1h
        delay = min(30 * (2 ** (self.request.retries or 0)), 3600)
        logger.warning(
            f"retry_redis_restore 第 {self.request.retries + 1} 次失败 "
            f"(order={order.order_no}): {exc}; {delay}s 后重试"
        )
        raise self.retry(exc=exc, countdown=delay)


@shared_task
@single_beat_instance(ttl=600)
def reconcile_stock():
    """
    对账已开始活动的 Redis 库存与 DB 有效库存。

    库存扣减改为 sync_stock_and_sales 批量异步后，DB available_stock 不再是
    实时值。真实 DB 库存 = available_stock - 未同步订单数 - Stream 在途订单数。
    对账时用 effective_db_stock 与 Redis 比较，避免误报漂移。

    Redis 侧用 Lua 脚本原子读取 stock + pending，避免两次独立调用之间的
    竞态（新扣减/消费）导致误报。
    """
    from django.db import transaction
    from django.utils import timezone
    from apps.seckill.models import SeckillActivity
    from apps.orders.models import Order
    from apps.seckill.services import SeckillService

    now = timezone.now()
    activities = SeckillActivity.objects.filter(
        status__in=[
            SeckillActivity.StatusChoices.PUBLISHED,
            SeckillActivity.StatusChoices.IN_PROGRESS,
        ],
        start_time__lte=now,
    )

    service = SeckillService()
    drifted = 0

    for activity in activities:
        # ── DB 侧：事务快照（REPEATABLE READ 保证一致性）──
        with transaction.atomic():
            activity.refresh_from_db()
            db_available = activity.available_stock
            un_synced = Order.objects.filter(
                activity_id=activity.pk,
                stock_synced=False,
            ).count()

        # ── Redis 侧：Lua 脚本原子读取 stock + pending ──
        redis_stock, pending_in_stream = service.get_stock_and_pending(activity.pk)

        # ── 对账公式：effective = available - un_synced - pending ──
        effective_db_stock = db_available - un_synced - pending_in_stream

        if redis_stock != effective_db_stock:
            logger.warning(
                f"库存漂移: activity={activity.pk} "
                f"redis={redis_stock} db_effective={effective_db_stock} "
                f"(available={db_available} un_synced={un_synced} "
                f"pending_stream={pending_in_stream})"
            )
            drifted += 1

    return {'checked': activities.count(), 'drifted': drifted}


@shared_task
@single_beat_instance(ttl=120)
def retry_pending_redis_restore():
    """
    定期扫描 seckill:restore_pending 集合，重试失败的 Redis 库存回补。

    独立于 reconcile_stock，职责单一：只处理取消订单时 restore_deduct 失败
    遗留的 order_id。集合通常为空，仅 Redis 故障期间有积压。

    幂等：每个 order_id 先 SREM 原子认领再回补，与 retry_redis_restore 并发安全。

    与 retry_redis_restore（单次订单的有界重试）互补：当 retry_redis_restore
    的 max_retries 耗尽后，此任务持续扫描集合，Redis 恢复后自动补回。
    """
    from apps.orders.models import Order
    from apps.seckill.services import SeckillService

    service = SeckillService()
    pending_ids = service.get_restore_pending_ids()
    if not pending_ids:
        return {'pending': 0, 'restored': 0}

    restored = 0
    for oid in pending_ids:
        # 原子认领：SREM 返回 0 = 已被 retry_redis_restore 领走，跳过
        if not service.claim_restore(oid):
            continue

        try:
            order = Order.objects.select_related('activity').get(pk=oid)
        except Order.DoesNotExist:
            continue

        try:
            service.restore_deduct(order.activity_id, order.user_id, restore_limit=False)
            restored += 1
            logger.info(
                f"retry_pending_restore 回补成功: order={order.order_no} "
                f"activity={order.activity_id}"
            )
        except Exception as e:
            # 回补失败：放回集合，等下次扫描
            try:
                service.mark_restore_pending(order.pk)
            except Exception:
                pass
            logger.error(
                f"retry_pending_restore 仍失败: order={order.order_no}: {e}"
            )
            alert('critical', 'redis_restore_failed',
                  f'order={order.order_no} activity={order.activity_id} '
                  f'待回补集合持续积压')

    return {'pending': len(pending_ids), 'restored': restored}


@shared_task
@single_beat_instance(ttl=10)
def sync_stock_and_sales():
    """
    批量同步库存扣减和销量累加（每 5 秒由 Beat 触发）。

    两阶段方案：
      阶段 1（无锁）：按主键升序取一批未同步订单 ID，预聚合。
      阶段 2（原子写入）：transaction.atomic 内重筛 stock_synced=False，
                       聚合后批量更新库存/销量/标记。

    注意：不使用 select_for_update 锁定 Order 行，因为 create_order 的高频
    INSERT 与 FOR UPDATE 会在 Order 表上产生死锁。single_beat_instance 锁
    已保证同一时刻只有一个 sync 任务执行，无需行级防重。
    """
    from apps.seckill.models import SeckillActivity
    from apps.products.models import Product
    from apps.orders.models import Order

    BATCH_SIZE = 500
    total_synced = 0
    # 时间预算：严格小于锁 ttl（10s），确保单次运行不会超过锁 TTL 
    # 而让下一轮 Beat 拿到锁、造成多实例并发（并发时 REPEATABLE READ 快照会导致库存静默多扣）。
    deadline = time.monotonic() + 9

    while True:
        # 时间预算用尽：提前退出，剩余未同步订单留给下一轮 Beat 处理。
        if time.monotonic() > deadline:
            logger.info("sync_stock_and_sales 达到时间预算，提前退出，剩余订单下轮处理")
            break

        # ── 阶段 1: 无锁聚合（不持有任何行锁）──
        # order_by('id') 保证每轮 batch 从最小未同步 ID 推进，方向确定不跳不重。
        batch_ids = list(
            Order.objects.filter(stock_synced=False)
                         .order_by('id')
                         .values_list('id', flat=True)[:BATCH_SIZE]
        )
        # 没有未同步订单退出
        if not batch_ids:
            break

        # 预聚合：在事务外完成 GROUP BY，不锁行。
        activity_counts = list(
            Order.objects.filter(id__in=batch_ids)
                         .values('activity_id')
                         .annotate(cnt=Count('id'))
        )
        product_counts = list(
            Order.objects.filter(id__in=batch_ids)
                         .values('product_id')
                         .annotate(cnt=Count('id'))
        )

        # ── 阶段 2: 原子写入（事务保证一致性，不加行锁避免与 INSERT 死锁）──
        with transaction.atomic():
            # 重筛：只处理此刻依然未同步的行（防止 阶段 1 到 阶段 2 之间被其他路径处理）。
            valid_ids = list(
                Order.objects.filter(id__in=batch_ids, stock_synced=False)
                             .values_list('id', flat=True)
            )
            if not valid_ids:
                continue  # 本批已被处理，取下一批

            # 重算计数（以 valid_ids 为准，覆盖 阶段 1 预聚合）。
            activity_counts = list(
                Order.objects.filter(id__in=valid_ids)
                             .values('activity_id')
                             .annotate(cnt=Count('id'))
            )
            product_counts = list(
                Order.objects.filter(id__in=valid_ids)
                             .values('product_id')
                             .annotate(cnt=Count('id'))
            )

            # 每个活动一条 UPDATE（替代原来 N 笔事务各一条行锁 UPDATE）。
            for row in activity_counts:
                SeckillActivity.objects.filter(pk=row['activity_id']).update(
                    available_stock=F('available_stock') - row['cnt']
                )

            # 每个商品一条 UPDATE。
            for row in product_counts:
                Product.objects.filter(pk=row['product_id']).update(
                    sales_count=F('sales_count') + row['cnt']
                )

            # 批量标记已同步（按主键列表更新，InnoDB 只锁 valid_ids 对应行）。
            Order.objects.filter(id__in=valid_ids).update(stock_synced=True)

        total_synced += len(valid_ids)

    return {'synced': total_synced}


@shared_task
@single_beat_instance(ttl=120)
def warm_up_activities():
    """
    自动预热即将开始的活动库存到 Redis。
    由 Celery Beat 每分钟调用，预热操作幂等。
    """
    from django.utils import timezone
    from datetime import timedelta
    from apps.seckill.models import SeckillActivity
    from apps.seckill.services import SeckillService

    now = timezone.now()
    upcoming = SeckillActivity.objects.filter(
        status=SeckillActivity.StatusChoices.PUBLISHED,
        start_time__lte=now + timedelta(minutes=10),
        start_time__gt=now,
    ).select_related('product')

    service = SeckillService()
    warmed = 0

    for activity in upcoming:
        if service.warm_up_activity(activity):
            warmed += 1

    return {'warmed_up': warmed}


@shared_task
@single_beat_instance(ttl=120)
def update_activity_status():
    """
    根据当前时间更新活动状态。
    由 Celery Beat 每分钟调用。

    注意：活动切到 IN_PROGRESS（进行中）前必须先成功预热 Redis 库存。
    否则会出现「活动进行中但 Redis 无 stock_key」→ 详情页把库存误判为 0
    显示「已抢光」，且下单 Lua 因 Redis 无 key 返回 SOLD_OUT，功能完全不可用。
    预热失败（如 Redis 瞬时不可用）时保持 PUBLISHED，下一分钟 Beat 自动重试，
    待 Redis 恢复后自动开始。
    """
    from django.utils import timezone
    from apps.seckill.models import SeckillActivity
    from apps.seckill.services import SeckillService

    now = timezone.now()
    service = SeckillService()

    # 即将开始的活动：先预热 Redis 库存，成功后才切 IN_PROGRESS。
    started_activities = SeckillActivity.objects.filter(
        status=SeckillActivity.StatusChoices.PUBLISHED,
        start_time__lte=now,
        end_time__gte=now,
    ).select_related('product')
    started = 0
    for activity in started_activities:
        if service.warm_up_activity(activity):
            activity.status = SeckillActivity.StatusChoices.IN_PROGRESS
            activity.save(update_fields=['status', 'updated_at'])
            started += 1
        else:
            logger.warning(
                f'活动 {activity.pk} Redis 预热失败，暂不开始，下次 Beat 重试'
            )

    # 进行中活动：Redis 重启 / key 过期导致库存键丢失时，自动补预热。
    # 否则「有库存却显示抢光」且下单 Lua 返回 SOLD_OUT，功能完全不可用。
    # warm_up_activity 默认幂等（warmed_key 存在即跳过）；Redis 重启后
    # warmed_key 一并丢失，故会按 DB available_stock 重建库存键。
    in_progress_activities = SeckillActivity.objects.filter(
        status=SeckillActivity.StatusChoices.IN_PROGRESS,
    ).select_related('product')
    repaired = 0
    for activity in in_progress_activities:
        if not service.get_detail_snapshot(activity.pk)['stock_present']:
            if service.warm_up_activity(activity):
                repaired += 1
            else:
                logger.warning(
                    f'活动 {activity.pk} 进行中补预热失败，下次 Beat 重试'
                )

    ended = SeckillActivity.objects.filter(
        status__in=[
            SeckillActivity.StatusChoices.PUBLISHED,
            SeckillActivity.StatusChoices.IN_PROGRESS,
        ],
        end_time__lt=now,
    ).update(status=SeckillActivity.StatusChoices.ENDED)

    return {'started': started, 'ended': ended, 'repaired': repaired}
