"""
Celery beat 多副本单例锁。

生产环境若启动多个 celery-beat 实例，定时任务会重复执行（如重复对账、重复预热、
重复扫描超时订单）。本装饰器用 Redis（default 缓存）的 SETNX 锁保证同一时刻仅一个
实例真正执行，其余实例跳过。Redis 不可用时保守放行（不阻断定时任务）。

"""
import logging

from django.core.cache import cache

logger = logging.getLogger(__name__)


def single_beat_instance(ttl: int = 120):
    """
    装饰器：保证被装饰的 beat 任务在 ttl 秒内只执行一次（跨 beat 实例）。

    :param ttl: 锁有效期（秒），应略大于任务执行耗时。
    """
    def decorator(func):
        def wrapper(*args, **kwargs):
            lock_key = f'beat:lock:{func.__module__}.{func.__name__}'
            try:
                acquired = cache.add(lock_key, '1', ttl)
            except Exception:
                # Redis 不可用时保守放行，避免定时任务整体停摆。
                logger.warning(f'beat 锁获取失败，保守放行：{func.__name__}')
                return func(*args, **kwargs)
            if not acquired:
                logger.info(f'beat 任务跳过（其他实例持有锁）：{func.__name__}')
                return {'skipped': 'lock_held'}
            try:
                return func(*args, **kwargs)
            finally:
                try:
                    cache.delete(lock_key)
                except Exception:
                    pass
        wrapper.__name__ = func.__name__
        wrapper.__doc__ = func.__doc__
        wrapper.__module__ = func.__module__
        wrapper.__qualname__ = func.__qualname__
        return wrapper
    return decorator
