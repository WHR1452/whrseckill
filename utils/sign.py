"""
用于秒杀防篡改的 API 请求签名工具。

流程：
1. 客户端在秒杀开始前申请签名 token
2. 服务端返回用 HMAC 签名的 {token, timestamp}
3. 客户端在秒杀请求中带上该签名 token
4. 服务端校验签名与时间戳新鲜度

签名包含随机 nonce：同一账号在同秒内多次请求会产生不同 signature，
配合 single-use（SETNX）既能防重放，又不会误杀真实并发。
"""
import hashlib
import hmac
import json
import logging
import secrets
import time

from django.conf import settings

logger = logging.getLogger(__name__)


def generate_sign_token(user_id: int, activity_id: int) -> dict:
    """
    生成用于秒杀请求校验的签名 token。
    返回包含 token、timestamp 和 nonce 的字典。

    每次调用生成随机 nonce，使同一账号同秒的并发请求获得唯一签名，
    避免 single-use 校验把真实并发当重放误杀。
    """
    timestamp = str(int(time.time()))
    nonce = secrets.token_hex(8)
    payload = f"{user_id}:{activity_id}:{timestamp}:{nonce}"
    #签名串：signature
    signature = hmac.new(
        settings.SECKILL_SIGN_SECRET.encode('utf-8'),
        payload.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()

    return {
        'token': f"{payload}:{signature}",
        'timestamp': timestamp,#返回时间戳方便前端计时，主动请求刷新token，也方便调试
        'nonce': nonce,
    }


def verify_sign_token(token: str, user_id: int, activity_id: int, max_age: int = 300) -> bool:
    """
    校验签名 token。
    有效返回 True，否则返回 False。

    Token 格式（5 段）：user_id:activity_id:timestamp:nonce:signature

    Args:
        token: 签名 token 字符串
        user_id: 期望的用户 ID
        activity_id: 期望的活动 ID
        max_age: token 最大有效时长（秒，默认 5 分钟）
    """
    try:
        parts = token.split(':')
        if len(parts) != 5:
            return False

        token_user_id, token_activity_id, timestamp, nonce, signature = parts

        # 校验用户与活动是否匹配
        if int(token_user_id) != user_id or int(token_activity_id) != activity_id:
            return False

        # 校验时间戳新鲜度
        if abs(int(time.time()) - int(timestamp)) > max_age:
            return False

        # 验证签名（含 nonce，与 generate 端一致）
        payload = f"{user_id}:{activity_id}:{timestamp}:{nonce}"
        expected_signature = hmac.new(
            settings.SECKILL_SIGN_SECRET.encode('utf-8'),
            payload.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(signature, expected_signature):
            return False

        # 一次性使用约束：通过 SETNX 将签名标记为已消费，使 token 在其有效
        # 窗口内无法被重放。若 Redis 不可用则失败关闭（购买流程本身也依赖 Redis）。
        # 由于 signature 已含随机 nonce，真实并发请求各自唯一，不会被误杀。
        from django_redis import get_redis_connection
        conn = get_redis_connection('seckill')
        used_key = f'seckill:sign:used:{signature}'
        # 不能成功创建缓存返回False，not False为真，最终返回False
        if not conn.set(used_key, '1', nx=True, ex=max_age):
            return False

        return True

    except (ValueError, TypeError):
        return False
    except Exception as e:
        logger.warning(f"签名令牌验证失败: {e}")
        return False
