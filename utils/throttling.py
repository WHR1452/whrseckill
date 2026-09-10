"""
秒杀限流自定义节流类。
"""
from rest_framework.throttling import SimpleRateThrottle


class SeckillRateThrottle(SimpleRateThrottle):
    """
    秒杀接口严格限流：每用户每秒最多 5 次请求。
    """
    scope = 'seckill'
    rate = '5/second'  # 每用户 5 次/秒（秒杀防刷）

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = f"seckill:{request.user.pk}"
        else:
            ident = self.get_ident(request)
        return self.cache_format % {
            'scope': self.scope,
            'ident': ident
        }


class BurstRateThrottle(SimpleRateThrottle):
    """
    突发限流：允许短时突发请求，但限制持续流量。每用户每分钟最多 30 次。
    """
    scope = 'burst'
    rate = '30/minute'

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = f"burst:{request.user.pk}"
        else:
            ident = self.get_ident(request)
        return self.cache_format % {
            'scope': self.scope,
            'ident': ident
        }


class LoginRateThrottle(SimpleRateThrottle):
    """
    登录接口防爆破：每 IP 每分钟最多 5 次，与全局匿名限流叠加，更严格。
    仅作用于登录/获取 token 路径。
    """

    scope = 'login'
    rate = '5/minute'

    def get_cache_key(self, request, view):
        return self.cache_format % {
            'scope': self.scope,
            'ident': self.get_ident(request),
        }
