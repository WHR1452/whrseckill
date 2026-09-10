"""
用于生成无冲突订单号的 Snowflake ID 生成器。

标准 64 位布局：
    1 位符号位 + 41 位时间戳 + 5 位数据中心 + 5 位工作节点 + 12 位序列号

时间戳相对于固定纪元计算，因此 ID 在数十年内都能保持紧凑。
"""
import logging
import os
import socket
import threading
import time

# 纪元：2020-01-01 00:00:00 UTC，单位毫秒。
_EPOCH = 1577836800000

_SEQUENCE_MASK = 0xFFF  # 12 位
_WORKER_SHIFT = 12
_DATACENTER_SHIFT = 17
_TIMESTAMP_SHIFT = 22


class SnowflakeIdGenerator:
    def __init__(self, worker_id: int = 1, datacenter_id: int = 1):
        self.worker_id = worker_id & 0x1F
        self.datacenter_id = datacenter_id & 0x1F
        self.sequence = 0
        self.last_timestamp = -1
        self._lock = threading.Lock()

    @staticmethod
    def _current_millis() -> int:
        return int(time.time() * 1000)

    def next_id(self) -> int:
        with self._lock:
            ts = self._current_millis()

            if ts < self.last_timestamp:
                raise RuntimeError(
                    f"Clock moved backwards, refusing to generate id "
                    f"({self.last_timestamp - ts}ms)"
                )

            if ts == self.last_timestamp:
                self.sequence = (self.sequence + 1) & _SEQUENCE_MASK
                if self.sequence == 0:
                    # 本毫秒内序列号已耗尽；等待下一毫秒。
                    while ts <= self.last_timestamp:
                        ts = self._current_millis()
            else:
                self.sequence = 0

            self.last_timestamp = ts

            return (
                ((ts - _EPOCH) << _TIMESTAMP_SHIFT)
                | (self.datacenter_id << _DATACENTER_SHIFT)
                | (self.worker_id << _WORKER_SHIFT)
                | self.sequence
            )


_generator = SnowflakeIdGenerator(
    worker_id=int(os.getenv('SNOWFLAKE_WORKER_ID', '1')),
    datacenter_id=int(os.getenv('SNOWFLAKE_DATACENTER_ID', '1')),
)


def generate_snowflake_id() -> int:
    """返回全局唯一的 snowflake id。"""
    return _generator.next_id()


# ============================================================
#  全局 worker_id 注册表（Redis 租约）
# ============================================================
# 雪花算法要求「所有并发建单进程共享同一 worker_id 命名空间且互不重复」，否则同毫秒 +
# 同 worker_id + 同 sequence 会生成字节级相同的 ID → 撞 order_no 唯一键。本项目建单进程
# 包括 gunicorn 多个 web worker、celery-worker 的 32 个 prefork 子进程，总量超过雪花
# 5bit worker_id 的 32 槽，故用 datacenter_id（同为 5bit）扩成 10bit = 1024 槽，并把
# 「分配」收口到 Redis 注册表：每个进程（fork 后）抢一个全局唯一逻辑 id，拆成
# datacenter = id // 32、worker = id % 32 喂给雪花生成器。
_CAPACITY = 1024            # 10 bit 逻辑槽（datacenter 5bit + worker 5bit）
_LEASE_TTL = 30            # 租约秒数：进程异常死掉后其 id 最多 30s 可被复用
_HEARTBEAT = 10            # 心跳续租间隔秒
_heartbeat_owner_pid = None
_REDIS = None              # 占位，_get_redis 内惰性赋值（fork 安全）


def _get_redis():
    """懒加载 Redis 客户端（fork 安全）。

    master 进程 import 本模块时不建连接，fork 后子进程首次调用才建，避免使用父进程的
    socket 文件描述符导致连接失效。不可达时返回 None，由调用方回退。
    socket_timeout=5 防止心跳线程在 Redis 半死不活（TCP 连接成功但不响应）时无限阻塞，
    确保续租失败能快速返回、fail_count 正常递增触发自杀。
    """
    global _REDIS
    if _REDIS is None:
        try:
            import redis
            _REDIS = redis.Redis.from_url(
                os.getenv("SECKILL_REDIS_URL", "redis://redis:6379/0"),
                socket_connect_timeout=3,
                socket_timeout=5,
            )
        except Exception as exc:  # noqa: BLE001
            logging.warning("[snowflake] Redis 客户端创建失败：%s", exc)
            _REDIS = False
    return _REDIS if _REDIS else None


def allocate_worker_id() -> int:
    """从 Redis 注册表抢一个全局唯一逻辑 id（0..1023）。

    用 SET key val NX EX 抢槽：抢到即占用，TTL 兜底回收，心跳续租保证「存活唯一」。
    从本进程 pid 出发线性探测，优先命中与自身相关的槽，减少跨进程争用。

    Redis 不可达时指数退避重试（1s → 2s → 4s → ... → 累计 ≤ 30s），仍失败则抛异常
    让进程启动失败——绝不回退 pid % 1024，因为两个进程拿到相同 worker_id 会在同毫秒
    生成字节级相同的 ID → 撞 order_no 唯一键。
    """
    pid = os.getpid()
    identity = f"{socket.gethostname()}:{pid}"
    max_wait = 30
    delay = 1
    waited = 0

    while True:
        r = _get_redis()
        if r is not None:
            start = pid % _CAPACITY
            for i in range(_CAPACITY):
                n = (start + i) % _CAPACITY
                try:
                    if r.set(
                        f"seckill:wid:{n}", identity, nx=True, ex=_LEASE_TTL
                    ):
                        return n
                except Exception as exc:  # noqa: BLE001
                    logging.warning(
                        "[snowflake] 抢槽 %d 异常：%s", n, exc
                    )
                    break  # Redis 连接问题，进入重试循环

        # Redis 不可达或抢槽全部失败：指数退避重试
        if waited + delay > max_wait:
            raise RuntimeError(
                f"[snowflake] Redis 注册表 {max_wait}s 内不可达，"
                f"拒绝回退 pid 派生（会撞 ID），进程终止"
            )
        logging.warning(
            "[snowflake] Redis 不可达，%ds 后重试（已等 %ds / %ds）",
            delay, waited, max_wait,
        )
        time.sleep(delay)
        waited += delay
        delay = min(delay * 2, max_wait - waited) if waited < max_wait else delay


def rebuild_generator(logical_id: int) -> None:
    """用全局唯一逻辑 id 重建雪花生成器实例，覆盖 fork 继承的旧单例。

    preload_app=True / celery prefork 下，_generator 在 master 已建好（默认 wid=1），
    子进程继承的是旧实例；必须在本进程内 new 一个并替换模块级 _generator。
    """
    global _generator
    _generator = SnowflakeIdGenerator(
        worker_id=logical_id % 32,
        datacenter_id=logical_id // 32,
    )
    os.environ["SNOWFLAKE_WORKER_ID"] = str(logical_id % 32)
    os.environ["SNOWFLAKE_DATACENTER_ID"] = str(logical_id // 32)


# Lua 条件续租脚本：仅当 key 的值等于本进程身份（host:pid）时才 EXPIRE，
# 防止给已被 TTL 回收并被其他进程抢占的槽续命。
# KEYS[1] = seckill:wid:{logical_id}
# ARGV[1] = {host}:{pid}（本进程身份）
# ARGV[2] = TTL 秒数
# 返回 1 = 续租成功，0 = 槽位已不属于自己（值不匹配或 key 不存在）
_CONDITIONAL_RENEW_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('EXPIRE', KEYS[1], ARGV[2])
else
    return 0
end
"""
_RENEW_SHA = None          # 惰性加载的脚本 SHA
_MAX_HEARTBEAT_FAIL = 2    # 连续续租失败次数阈值，达到后自杀


def start_heartbeat(logical_id: int) -> None:
    """后台守护线程定期续租本进程占用的 worker_id 槽，避免被 TTL 错误回收。

    同一进程只起一个心跳线程（用 pid 去重）；多进程各自独立续租自己的槽。

    安全机制：
    - Lua 条件续租：仅当 GET key == {host}:{pid} 才 EXPIRE，杜绝给别人的槽续命。
      若返回 0（槽位已不属于自己），视为续租失败。
    - 连续 _MAX_HEARTBEAT_FAIL 次失败 → os._exit(1) 自杀。
      2 次 × 10s 间隔 = 20s < TTL 30s，保证自杀时槽位尚未被回收，
      不会在自杀前被新进程抢占同一 logical_id。
    - socket_timeout=5（见 _get_redis）确保 Redis 半死不活时不会无限阻塞。
    """
    global _heartbeat_owner_pid
    if _heartbeat_owner_pid == os.getpid():
        return
    _heartbeat_owner_pid = os.getpid()

    identity = f"{socket.gethostname()}:{os.getpid()}"
    key = f"seckill:wid:{logical_id}"

    def _beat() -> None:
        global _RENEW_SHA
        fail_count = 0

        while True:
            time.sleep(_HEARTBEAT)
            try:
                r = _get_redis()
                if r is None:
                    fail_count += 1
                else:
                    # 惰性加载 Lua 脚本
                    if _RENEW_SHA is None:
                        _RENEW_SHA = r.script_load(_CONDITIONAL_RENEW_SCRIPT)
                    try:
                        result = r.evalsha(
                            _RENEW_SHA, 1, key, identity, str(_LEASE_TTL)
                        )
                    except Exception:
                        # NOSCRIPT 等脚本错误：重新加载一次
                        _RENEW_SHA = None
                        _RENEW_SHA = r.script_load(_CONDITIONAL_RENEW_SCRIPT)
                        result = r.evalsha(
                            _RENEW_SHA, 1, key, identity, str(_LEASE_TTL)
                        )

                    if result == 1:
                        fail_count = 0  # 续租成功，清零
                    else:
                        # 返回 0：槽位已不属于本进程（被 TTL 回收或被抢占）
                        fail_count += 1
                        logging.error(
                            "[snowflake] 条件续租返回 0：槽位 %d 已不属于 %s",
                            logical_id, identity,
                        )

                if fail_count >= _MAX_HEARTBEAT_FAIL:
                    logging.critical(
                        "[snowflake] 连续 %d 次续租失败，自杀防止撞 ID "
                        "(logical_id=%d identity=%s)",
                        fail_count, logical_id, identity,
                    )
                    os._exit(1)

            except Exception as exc:  # noqa: BLE001
                fail_count += 1
                logging.warning(
                    "[snowflake] 心跳异常 (fail=%d)：%s", fail_count, exc,
                )
                if fail_count >= _MAX_HEARTBEAT_FAIL:
                    logging.critical(
                        "[snowflake] 连续 %d 次续租失败，自杀防止撞 ID "
                        "(logical_id=%d identity=%s)",
                        fail_count, logical_id, identity,
                    )
                    os._exit(1)

    threading.Thread(target=_beat, daemon=True).start()
