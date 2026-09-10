"""
轻量级风控：购买频率滑窗 + 安全验证挑战（验证码）+ 设备指纹钩子。

用于拦截脚本秒杀 / 异常高频下单。
- 频率滑窗：同一用户 / 设备在窗口内下单次数超阈值即要求安全验证。
- 验证码：服务端签发带签名的一次性算术挑战 token，客户端作答后服务端校验
  （不依赖第三方验证码服务，便于本地演示；可平滑替换为图形验证码）。
- 设备指纹：读取 X-Device-Id 请求头（前端生成并持久化），纳入风控计数维度。

Redis 不可用时各函数保守放行，不阻断正常用户下单。
"""
import hashlib
import hmac
import logging
import random
import time

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


def _device_key(user_id, device_id):
    base = f'risk:purchase:{user_id}'
    if device_id:
        base += f':{device_id}'
    return base


def check_purchase_rate(user_id, device_id=None, limit: int = 10, window: int = 60) -> bool:
    """固定窗计数：窗口内下单次数 <= limit 返回 True（放行），否则 False。"""
    key = _device_key(user_id, device_id)
    try:
        count = cache.incr(key)
        if count == 1:
            cache.expire(key, window)
    except Exception:
        return True  # Redis 不可用时放行
    return count <= limit


def reset_purchase_rate(user_id, device_id=None):
    """清除频率计数（验证码通过后调用）。"""
    try:
        cache.delete(_device_key(user_id, device_id))
    except Exception:
        pass


def issue_captcha() -> dict:
    """签发一次性算术验证码挑战，返回 {token, question}。"""
    a, b = random.randint(1, 9), random.randint(1, 9)
    answer = a + b
    expire = int(time.time()) + 120
    payload = f'{answer}:{expire}'
    sig = hmac.new(
        settings.SECKILL_SIGN_SECRET.encode('utf-8'),
        payload.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()
    return {'token': f'{payload}:{sig}', 'question': f'{a} + {b} = ?'}


def verify_captcha(token: str, answer) -> bool:
    """校验验证码挑战：签名有效、未过期且答案正确。"""
    if not token or answer is None:
        return False
    try:
        parts = token.split(':')
        if len(parts) != 3:
            return False
        exp_answer, expire, sig = parts
        if int(time.time()) > int(expire):
            return False
        expected = hmac.new(
            settings.SECKILL_SIGN_SECRET.encode('utf-8'),
            f'{exp_answer}:{expire}'.encode('utf-8'),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return False
        return str(int(answer)) == exp_answer
    except (ValueError, TypeError):
        return False
