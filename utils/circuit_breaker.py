"""
轻量级熔断器（接口级熔断）。

作用：当被保护依赖（如 Redis / 秒杀链路）连续失败达到阈值，熔断期内直接拒绝
请求并返回友好提示，给依赖恢复时间，避免雪崩式连锁失败。

说明：熔断状态存放在 default 缓存（Redis），可跨 worker 共享。Redis 不可用时
保守放行（allow 永远返回 True），不阻断正常流量。
"""
import logging
import time

from django.core.cache import cache

logger = logging.getLogger(__name__)


class CircuitBreaker:
    """简单的 closed / open 两态熔断器（冷却后自动恢复，无半开态）。"""

    def __init__(self, name: str, failure_threshold: int = 5, cooldown: int = 30):
        self.name = name
        self.failure_threshold = failure_threshold
        self.cooldown = cooldown
        self.state_key = f'breaker:{name}:open_until'
        self.fail_key = f'breaker:{name}:fail_count'

    @staticmethod
    def _now() -> int:
        return int(time.time())

    def allow(self) -> bool:
        """是否允许请求通过。熔断中返回 False。"""
        try:
            open_until = cache.get(self.state_key)
        except Exception:
            return True  # Redis 不可用时保守放行
        if open_until and open_until > self._now():
            return False
        return True

    def record_failure(self):
        try:
            fails = cache.incr(self.fail_key)
            if fails == 1:
                cache.expire(self.fail_key, self.cooldown * 2)
            if fails >= self.failure_threshold:
                cache.set(self.state_key, self._now() + self.cooldown, self.cooldown)
                logger.warning(f'熔断器打开：{self.name}（{fails} 次连续失败）')
        except Exception:
            pass

    def record_success(self):
        try:
            cache.delete(self.fail_key)
            cache.delete(self.state_key)
        except Exception:
            pass
