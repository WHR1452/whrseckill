"""
秒杀 Redis 服务层。

处理秒杀的全部 Redis 操作：
- 库存预热（活动开始前将库存加载进 Redis）
- 通过单个 Lua 原子脚本完成库存扣减并下单入队（不丢单）
- 基于 Redis Stream 消费组的可靠异步建单
- 建单结果缓存（前端短轮询直接读 Redis，避免查 MySQL）
"""
import json
import logging

from django.conf import settings
from django_redis import get_redis_connection
from redis.exceptions import NoScriptError

logger = logging.getLogger(__name__)

# Redis 键前缀
STOCK_KEY = 'seckill:stock:{activity_id}'
SOLD_KEY = 'seckill:sold:{activity_id}'
# 限购库存：Hash 结构，field=user_id，value=该用户已购数量（HINCRBY 原子自增）。
# 相比 per-user String，单 key 便于活动级整体过期与统一清理。
LIMIT_KEY = 'seckill:limit:{activity_id}'
ACTIVITY_KEY = 'seckill:activity:{activity_id}'
# 预热状态标记：值为 '1' 表示库存已加载进 Redis。业务执行前先检查此标记，
# 不存在则判定「未预热」→ 拒绝服务并触发懒加载（见 ensure_warmed）。
READY_KEY = 'seckill:ready:{activity_id}'
# 预热时写入的库存版本号（对应 SeckillActivity.stock_version）。用于 CAS 覆盖：
# 仅当 Redis 记录的版本低于 DB 当前版本时才允许覆盖，防止陈旧预热覆盖最新库存。
READY_VERSION_KEY = 'seckill:ready:{activity_id}:version'
# 懒加载预热分布式锁：保证「未预热」时只有一个实例执行预热拉取。
WARM_LOCK_KEY = 'seckill:lock:warm:{activity_id}'

# 用作可靠下单队列的 Redis Stream（通过消费组实现至少一次投递）
ORDER_STREAM = 'seckill:order:stream'
ORDER_GROUP = 'order-creators'

# 取消订单 Redis 库存回补待处理集合：Set 结构，member = order_id（字符串）。
# restore_deduct 失败时 SADD 加入，成功后 SREM 移除。
# reconcile_stock 对账时 SMEMBERS 遍历兜底重试。
RESTORE_PENDING_KEY = 'seckill:restore_pending'

# 建单结果缓存：key = seckill:result:{order_no}，value = JSON payload。
# consumer 建单成功后 SET，前端短轮询 GET 读此 key，避免直接查 MySQL。
# TTL 5 分钟，覆盖前端最长 30s 轮询窗口，留足余量。
RESULT_KEY = 'seckill:result:{order_no}'
RESULT_TTL = 300  # 秒

# 抢购结果码（由 Lua 脚本返回）
SUCCESS = 1
SOLD_OUT = -1
LIMIT_REACHED = -2
SYSTEM_ERROR = -3
# 未预热：Redis 中无 stock_key / ready 标记缺失。不同于 SOLD_OUT，业务层应
# 触发懒加载预热并向客户端返回「稍后重试」，而非「已抢光」。
UNPREPARED = -4

# 从 utils/redis/ 加载 Lua 脚本（独立 .lua 文件，便于维护和语法高亮）
from utils.redis import (
    RELEASE_LOCK_SCRIPT,
    DEDUCT_AND_ENQUEUE_SCRIPT,
    GET_STOCK_AND_PENDING_SCRIPT,
)


class SeckillService:
    """秒杀 Redis 操作的服务类。"""

    def __init__(self):
        # 专用于秒杀热点数据的 Redis 连接，与通用缓存隔离
        # （见 settings 中的 CACHES['seckill']）。
        self.conn = get_redis_connection('seckill')
        self._lua_sha = None
        self._release_lock_script = None
        self._stock_pending_sha = None

    @property
    def lua_sha(self):
        """惰性加载 Lua 脚本。"""
        if self._lua_sha is None:
            self._lua_sha = self.conn.script_load(DEDUCT_AND_ENQUEUE_SCRIPT)
        return self._lua_sha

    def _evalsha(self, num_keys, *keys_and_args):
        """执行已加载的 Lua 脚本，遇到 NOSCRIPT 时自动透明地重新加载。"""
        try:
            return self.conn.evalsha(self.lua_sha, num_keys, *keys_and_args)
        except NoScriptError:
            # 脚本缓存已被清空（如 Redis 重启）；重新加载并重试一次。
            self._lua_sha = None
            self._lua_sha = self.conn.script_load(DEDUCT_AND_ENQUEUE_SCRIPT)
            return self.conn.evalsha(self.lua_sha, num_keys, *keys_and_args)

    @property
    def release_lock_script(self):
        """惰性加载释放锁的 Lua 脚本（基于 token 的安全删除）。"""
        if self._release_lock_script is None:
            self._release_lock_script = self.conn.register_script(RELEASE_LOCK_SCRIPT)
        return self._release_lock_script

    def acquire_warm_lock(self, activity_id, token, expire: int = 30) -> bool:
        """获取懒加载预热分布式锁；成功返回 True（唯一拉取者）。

        使用 SET NX EX：仅当锁不存在时设置，避免多实例并发重复预热。
        token 为随机值，释放时需校验，防止误删他人持有的锁。
        """
        lock_key = WARM_LOCK_KEY.format(activity_id=activity_id)
        return bool(self.conn.set(lock_key, token, nx=True, ex=expire))

    def release_warm_lock(self, activity_id, token):
        """释放预热锁：仅当锁值等于持有者 token 时才删除（防误删）。"""
        lock_key = WARM_LOCK_KEY.format(activity_id=activity_id)
        try:
            self.release_lock_script(keys=[lock_key], args=[token])
        except Exception:
            logger.warning(f'释放预热锁失败：activity={activity_id}')

    def warm_up_activity(self, activity, force: bool = False) -> bool:
        """将活动库存预热加载进 Redis，使用乐观锁版本控制。

        版本号 CAS：仅当 Redis 记录的预热版本低于 DB 的 stock_version 时才覆盖，
        防止旧数据（如 Redis 重启前的陈旧预热）覆盖最新库存。force=True 时跳过
        版本检查，强制重建（用于懒加载拉取 / 管理后台手动预热）。

        返回：
            若已预热（或已存在相等/更新的版本）返回 True，出错返回 False。
        """
        try:
            stock_key = STOCK_KEY.format(activity_id=activity.pk)
            sold_key = SOLD_KEY.format(activity_id=activity.pk)
            limit_key = LIMIT_KEY.format(activity_id=activity.pk)
            activity_key = ACTIVITY_KEY.format(activity_id=activity.pk)
            ready_key = READY_KEY.format(activity_id=activity.pk)
            ready_version_key = READY_VERSION_KEY.format(activity_id=activity.pk)

            from datetime import timedelta
            ttl = int((activity.end_time - activity.start_time).total_seconds()) + 86400

            db_version = int(activity.stock_version)
            # 版本号 CAS：已有更新（或等于）预热则不覆盖，除非 force。
            if not force:
                redis_version = self.conn.get(ready_version_key)
                redis_version = int(redis_version) if redis_version is not None else -1
                if redis_version >= db_version:
                    logger.info(
                        f"活动 {activity.pk} 已预热 (v{redis_version}>={db_version})，跳过"
                    )
                    return True

            pipe = self.conn.pipeline()
            pipe.set(stock_key, activity.available_stock)
            pipe.set(sold_key, 0)
            pipe.delete(limit_key)  # 限购计数重置（首次购买 HINCRBY 自动创建 field）

            activity_info = {
                'id': activity.pk,
                'product_id': activity.product_id,
                'seckill_price': str(activity.seckill_price),
                'original_price': str(activity.product.original_price),
                'limit_per_user': activity.limit_per_user,
                'start_time': activity.start_time.isoformat(),
                'end_time': activity.end_time.isoformat(),
                'status': activity.status,
            }
            pipe.set(activity_key, json.dumps(activity_info))

            pipe.set(ready_key, '1')
            pipe.set(ready_version_key, db_version)

            pipe.expire(stock_key, ttl)
            pipe.expire(sold_key, ttl)
            pipe.expire(limit_key, ttl)
            pipe.expire(activity_key, ttl)
            pipe.expire(ready_key, ttl)
            pipe.expire(ready_version_key, ttl)
            pipe.execute()

            logger.info(f"活动 {activity.pk} 预热完成: stock={activity.available_stock} v{db_version}")
            return True
        except Exception as e:
            logger.error(f"活动 {activity.pk} 预热失败: {e}")
            return False

    def ensure_warmed(self, activity_id: int) -> bool:
        """懒加载预热：未预热（Redis 重启 / key 丢失）时由持锁实例从 DB 拉取库存。

        使用分布式锁保证同一时刻只有一个实例执行预热拉取（防惊群）。
        锁用随机 token，释放时校验 token 防止误删他人持有的锁。
        其他实例未抢到锁时短轮询 READY 标记，超时则兜底重试一次。
        """
        import time
        import uuid

        from apps.seckill.models import SeckillActivity

        token = uuid.uuid4().hex
        if not self.acquire_warm_lock(activity_id, token):
            # 其他实例正在预热，短轮询等待其完成。
            ready_key = READY_KEY.format(activity_id=activity_id)
            for _ in range(10):
                if self.conn.exists(ready_key):
                    return True
                time.sleep(0.1)
            # 超时仍未就绪：兜底强制预热一次（幂等写同值，安全）。
        try:
            activity = SeckillActivity.objects.get(pk=activity_id)
            return self.warm_up_activity(activity, force=True)
        except SeckillActivity.DoesNotExist:
            logger.warning(f'ensure_warmed 活动不存在：{activity_id}')
            return False
        except Exception as e:
            logger.error(f'ensure_warmed 失败：activity={activity_id}, {e}')
            return False
        finally:
            self.release_warm_lock(activity_id, token)

    def try_purchase(self, activity_id: int, user_id: int, limit_per_user: int,
                     order_no: str = None) -> int:
        """
        尝试购买：通过单个 Lua 脚本，原子性地检查库存和限购规则、扣减库存，并将订单请求放入队列。

        order_no: 全局唯一订单号（后端在入队时生成，SK 前缀 + 雪花），作为
            Stream 去重键与建单幂等键。未传时自动生成，便于测试/兜底。

        返回值：
            SUCCESS (1)：库存扣减成功，且订单请求已入队
            SOLD_OUT (-1)：库存已售罄
            LIMIT_REACHED (-2)：用户达到个人限购数量
            SYSTEM_ERROR (-3)：Redis 发生错误（需与“售罄”状态区分）
        """
        stock_key = STOCK_KEY.format(activity_id=activity_id)
        limit_key = LIMIT_KEY.format(activity_id=activity_id)
        sold_key = SOLD_KEY.format(activity_id=activity_id)
        ready_key = READY_KEY.format(activity_id=activity_id)

        if order_no is None:
            from apps.orders.models import Order
            order_no = Order.generate_order_no('SK')

        try:
            result = self._evalsha(
                5,
                stock_key,
                limit_key,
                sold_key,
                ORDER_STREAM,
                ready_key,
                str(activity_id),
                str(user_id),
                str(limit_per_user),
                order_no,
            )
            return int(result)
        except Exception as e:
            # Redis 故障绝不能向用户报告为「已售罄」。
            logger.error(
                f"秒杀扣减系统异常: activity={activity_id}, "
                f"user={user_id}, err={e}"
            )
            return SYSTEM_ERROR

    # ------------------------------------------------------------------
    # Stream 消费组辅助方法（可靠的至少一次下单队列）
    # ------------------------------------------------------------------
    def ensure_stream_group(self):
        """若消费组不存在则创建。"""
        try:
            self.conn.xgroup_create(ORDER_STREAM, ORDER_GROUP, id='0', mkstream=True)
        except Exception:
            # 消费组已存在（BUSYGROUP）—— 可安全忽略。
            pass

    @staticmethod
    def _decode_fields(fields: dict) -> dict:
        """将 Redis 返回的 bytes 键/值解码为 str。"""
        return {
            (k.decode() if isinstance(k, bytes) else k): (v.decode() if isinstance(v, bytes) else v)
            for k, v in fields.items()
        }

    def consume_stream(self, consumer: str, count: int = 200, block: int = 2000):
        """
        通过消费组从 Stream 读取一批新消息。
        返回 (entry_id, fields_dict) 列表，字段已解码为 str。
        """
        self.ensure_stream_group()
        try:
            result = self.conn.xreadgroup(
                ORDER_GROUP,
                consumer,
                {ORDER_STREAM: '>'},
                count=count,
                block=block,
            )
        except Exception as e:
            logger.error(f"Stream 读取失败: {e}")
            return []

        entries = []
        for _stream, messages in result:
            for entry_id, fields in messages:
                entries.append((entry_id, self._decode_fields(fields)))
        return entries

    def ack_message(self, entry_id: str):
        """确认一条已成功处理的 Stream 消息。"""
        try:
            self.conn.xack(ORDER_STREAM, ORDER_GROUP, entry_id)
        except Exception as e:
            logger.error(f"Stream 消息 ACK 失败 {entry_id}: {e}")

    def reclaim_pending(self, consumer: str, count: int = 100):
        """
        回收已挂起（未确认）超过 60 秒的消息，
        例如 worker 在处理中途崩溃后。返回 (entry_id, fields_dict) 列表。
        """
        self.ensure_stream_group()
        try:
            claimed = self.conn.xautoclaim(
                ORDER_STREAM,
                ORDER_GROUP,
                consumer,
                min_idle_time=60000,
                start_id='0',
                count=count,
            )
            if not claimed:
                return []
            return [(entry_id, self._decode_fields(fields)) for entry_id, fields in claimed[1]]
        except Exception as e:
            logger.error(f"Stream 待处理消息回收失败: {e}")
            return []

    def restore_deduct(self, activity_id: int, user_id: int, restore_limit: bool = True):
        """
        补偿 Redis 扣减（库存 / 已售 / 限购计数）。

        restore_limit:
          True  （默认）— 同时回退限购计数（HINCRBY -1）。用于「订单根本没建成」
                    的补偿场景：库存漂移(create_order 返回 None)、流消息永久失败
                    (_compensate_failed_request)。此时用户并未成功购买，应释放购买权。
          False        — 仅回补库存与已售，不动限购计数。用于「用户/超时取消一份
                    已建成的订单」：按单用户永久限额需求，取消不恢复购买权，
                    用户仍受该活动限购约束（库存归还他人，购买名额不归还本人）。
        """
        stock_key = STOCK_KEY.format(activity_id=activity_id)
        limit_key = LIMIT_KEY.format(activity_id=activity_id)
        sold_key = SOLD_KEY.format(activity_id=activity_id)
        pipe = self.conn.pipeline()
        pipe.incr(stock_key)
        if restore_limit:
            pipe.hincrby(limit_key, str(user_id), -1)
        pipe.decr(sold_key)
        pipe.execute()
        logger.warning(
            f"Redis 扣减回补: activity={activity_id} user={user_id} "
            f"(restore_limit={restore_limit})"
        )

    def restore_deduct_with_tracking(self, order_id: int, activity_id: int,
                                     user_id: int) -> bool:
        """
        即时回补路径（取消订单首次尝试）。

        直接执行 restore_deduct，成功后 SREM 清理（幂等安全：此时集合中
        可能根本没有这个 order_id，SREM 对不存在的 member 返回 0，无副作用）。
        失败时调用方负责 SADD 加入集合 + 派重试。

        注意：此方法不做并发认领。重试路径请用 claim_restore + restore_deduct。
        """
        self.restore_deduct(activity_id, user_id, restore_limit=False)
        self.conn.srem(RESTORE_PENDING_KEY, str(order_id))
        return True

    def claim_restore(self, order_id: int) -> bool:
        """
        原子认领：SREM 返回 1 = 我拿到了这笔回补权；返回 0 = 已被其他任务领走。

        用于 retry_redis_restore / retry_pending_redis_restore 等重试路径，
        防止两个任务并发处理同一个 order_id 导致库存重复回补。
        """
        return bool(self.conn.srem(RESTORE_PENDING_KEY, str(order_id)))

    def mark_restore_pending(self, order_id: int):
        """将 order_id 加入待回补集合，供 retry / reconcile 重试。"""
        self.conn.sadd(RESTORE_PENDING_KEY, str(order_id))

    def get_restore_pending_ids(self) -> list:
        """获取全部待回补 order_id 列表（SMEMBERS）。"""
        members = self.conn.smembers(RESTORE_PENDING_KEY)
        return [int(m) for m in members]

    # ------------------------------------------------------------------
    # 建单结果缓存（替代原 SSE pub/sub 推送）
    # ------------------------------------------------------------------
    def set_result(self, order_no: str, status: str, order_status: str = '',
                   stock_synced: bool = True):
        """将建单结果写入 Redis 缓存，前端短轮询直接 GET 读取。"""
        key = RESULT_KEY.format(order_no=order_no)
        payload = json.dumps({
            'status': status,
            'order_id': order_no,
            'order_status': order_status,
            'stock_synced': stock_synced,
        })
        self.conn.set(key, payload, ex=RESULT_TTL)

    def get_result(self, order_no: str):
        """从 Redis 读取建单结果缓存；key 不存在返回 None。"""
        key = RESULT_KEY.format(order_no=order_no)
        raw = self.conn.get(key)
        if raw is None:
            return None
        return json.loads(raw)

    def get_detail_snapshot(self, activity_id: int, user_id: int = None) -> dict:
        """在单次 pipeline 中读取库存 + 已售（+ 用户已购数量）。

        返回 stock_present 标志：True 表示 Redis 中确实存在 stock_key（其
        值可能是 0，代表真售罄）；False 表示 stock_key 不存在（未预热 /
        Redis 重启丢失 / key 过期）。调用方必须据此区分「真售罄」与
        「库存键缺失」，缺失时不能当作售罄，应降级 DB 或触发懒加载预热。
        """
        stock_key = STOCK_KEY.format(activity_id=activity_id)
        sold_key = SOLD_KEY.format(activity_id=activity_id)
        limit_key = LIMIT_KEY.format(activity_id=activity_id)

        pipe = self.conn.pipeline()
        if user_id is not None:
            # 限购为 Hash：field=user_id，HGET 读取该用户已购数量
            pipe.get(stock_key)
            pipe.get(sold_key)
            pipe.hget(limit_key, str(user_id))
            values = pipe.execute()
            bought = int(values[2]) if values[2] is not None else 0
        else:
            pipe.get(stock_key)
            pipe.get(sold_key)
            values = pipe.execute()
            bought = 0

        stock_present = values[0] is not None
        stock = int(values[0]) if stock_present else 0
        sold = int(values[1]) if values[1] is not None else 0

        return {
            'stock': stock,
            'sold': sold,
            'user_bought': bought,
            'stock_present': stock_present,
        }

    # ------------------------------------------------------------------
    # 读取辅助方法
    # ------------------------------------------------------------------
    def get_activity_stock(self, activity_id: int) -> int:
        """从 Redis 读取当前库存。"""
        stock = self.conn.get(STOCK_KEY.format(activity_id=activity_id))
        return int(stock) if stock is not None else 0

    def get_stock_and_pending(self, activity_id: int) -> tuple:
        """
        原子读取 Redis 库存 + Stream 消费组 pending 数。

        用于对账：避免两次独立 Redis 调用之间的竞态（新扣减/消费）导致误报漂移。
        返回 (stock, pending)。
        """
        stock_key = STOCK_KEY.format(activity_id=activity_id)
        try:
            if self._stock_pending_sha is None:
                self._stock_pending_sha = self.conn.script_load(GET_STOCK_AND_PENDING_SCRIPT)
            result = self.conn.evalsha(
                self._stock_pending_sha,
                1,  # KEYS 数量
                stock_key,  # KEYS[1]
                ORDER_STREAM,  # ARGV[1]
                ORDER_GROUP,  # ARGV[2]
            )
            return result[0], result[1]
        except NoScriptError:
            # 脚本缓存已被清空（如 Redis 重启）；重新加载并重试一次。
            self._stock_pending_sha = self.conn.script_load(GET_STOCK_AND_PENDING_SCRIPT)
            result = self.conn.evalsha(
                self._stock_pending_sha,
                1,
                stock_key,
                ORDER_STREAM,
                ORDER_GROUP,
            )
            return result[0], result[1]

    def get_activity_info(self, activity_id: int) -> dict:
        """从 Redis 读取缓存的活动信息。"""
        data = self.conn.get(ACTIVITY_KEY.format(activity_id=activity_id))
        return json.loads(data) if data else {}

    def get_sold_count(self, activity_id: int) -> int:
        """从 Redis 读取已售数量。"""
        sold = self.conn.get(SOLD_KEY.format(activity_id=activity_id))
        return int(sold) if sold is not None else 0

    def get_user_purchase_count(self, activity_id: int, user_id: int) -> int:
        """获取某用户在某活动中的购买数量（Hash 的 field=user_id）。"""
        count = self.conn.hget(LIMIT_KEY.format(activity_id=activity_id), str(user_id))
        return int(count) if count is not None else 0

    def cleanup_activity(self, activity_id: int):
        """清理某活动相关的全部 Redis 键。"""
        keys_to_delete = [
            STOCK_KEY.format(activity_id=activity_id),
            SOLD_KEY.format(activity_id=activity_id),
            ACTIVITY_KEY.format(activity_id=activity_id),
            READY_KEY.format(activity_id=activity_id),
            READY_VERSION_KEY.format(activity_id=activity_id),
            LIMIT_KEY.format(activity_id=activity_id),
            WARM_LOCK_KEY.format(activity_id=activity_id),
        ]

        if keys_to_delete:
            self.conn.delete(*keys_to_delete)

        logger.info(f"活动 {activity_id} 相关键已清理")
