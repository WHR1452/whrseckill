"""
缓存工具：集中处理缓存三防（穿透 / 击穿 / 雪崩）与 Redis 故障安全降级。

- 雪崩：random_ttl 在基础 TTL 上叠加随机抖动，避免大量 key 同时失效。
- 击穿：cached_hot_list 用 SETNX 互斥锁保证热点 key 失效瞬间仅一个请求回源。
- 穿透：cached_hot_list 对空结果集用更短 TTL 缓存，避免恶意查询反复打 DB。
- 降级：safe_cache_get / safe_cache_set 在 Redis 不可用时静默降级（不抛异常），
  列表查询退化为直接读 DB，不影响主流程可用性。
"""
import logging
import random
import time

from django.core.cache import cache

logger = logging.getLogger(__name__)

# 互斥重建锁默认有效期（秒）：防止持锁进程崩溃导致 key 永久无法重建。
CACHE_REBUILD_LOCK_TTL = 10


def random_ttl(base_ttl: int, jitter: int = 30) -> int:
    """基础 TTL 叠加 0~jitter 秒随机抖动，缓解缓存雪崩。"""
    if jitter <= 0:
        return base_ttl
    return base_ttl + random.randint(0, jitter)


def safe_cache_get(key):
    """安全读取缓存：Redis 不可用时返回 None（降级），不向上抛异常。"""
    try:
        return cache.get(key)
    except Exception as e:
        logger.warning(f'缓存读取失败（Redis 可能不可用），降级: {e}')
        return None


def safe_cache_set(key, value, timeout: int):
    """安全写入缓存：Redis 不可用时静默忽略，不阻断主流程。"""
    try:
        cache.set(key, value, timeout=timeout)
    except Exception as e:
        logger.warning(f'缓存写入失败（Redis 可能不可用），降级: {e}')


def cached_hot_list(cache_key: str, generator, base_ttl: int,
                    jitter: int = 30, empty_ttl: int = 60):
    """
    带三重防护的「热点列表」缓存读取。

    :param cache_key: 缓存键
    :param generator: 无参可调用对象，返回需缓存的序列化数据（dict）。
                      抛异常时返回 None（调用方降级走 DB）。
    :param base_ttl: 正常结果的基础 TTL（秒）
    :param jitter: 雪崩防护的随机抖动上限（秒）
    :param empty_ttl: 空结果集的 TTL（秒，较短）
    :return: 缓存/新生成的数据；generator 抛异常或抢锁失败且无旧值则返回 None
    """
    cached = safe_cache_get(cache_key)
    if cached is not None:
        return cached

    # 未命中：用 SETNX 抢重建锁（cache.add 在 key 不存在时才写入成功）。
    lock_key = f'{cache_key}:lock'
    try:
        acquired = cache.add(lock_key, '1', CACHE_REBUILD_LOCK_TTL)
    except Exception:
        # Redis 不可用时保守放行，直接回源（降级到 DB）。
        acquired = True
    if not acquired:
        # 未抢到锁：短暂等待锁释放后重试读缓存（大概率已回填），否则降级。
        time.sleep(min(CACHE_REBUILD_LOCK_TTL, 0.2))
        return safe_cache_get(cache_key)

    try:
        data = generator()
        # 穿透防护：空结果集用更短 TTL 缓存，避免重复打 DB。
        is_empty = isinstance(data, dict) and not data.get('data')
        ttl = empty_ttl if is_empty else random_ttl(base_ttl, jitter)
        safe_cache_set(cache_key, data, ttl)
        return data
    except Exception as e:
        logger.error(f'缓存生成失败 key={cache_key}: {e}')
        return None
    finally:
        try:
            cache.delete(lock_key)
        except Exception:
            pass
