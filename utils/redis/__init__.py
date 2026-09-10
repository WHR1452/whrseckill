"""
Redis Lua 脚本加载器。

从 utils/redis/*.lua 文件加载脚本内容，供 SeckillService 使用。
"""
import os
from pathlib import Path

# 脚本目录
SCRIPTS_DIR = Path(__file__).parent


def load_script(filename: str) -> str:
    """
    加载指定的 Lua 脚本文件内容。

    Args:
        filename: 脚本文件名（如 'deduct_and_enqueue.lua'）

    Returns:
        脚本内容的字符串
    """
    script_path = SCRIPTS_DIR / filename
    with open(script_path, 'r', encoding='utf-8') as f:
        return f.read()


# 预加载所有脚本（模块导入时执行一次）
RELEASE_LOCK_SCRIPT = load_script('release_lock.lua')
DEDUCT_AND_ENQUEUE_SCRIPT = load_script('deduct_and_enqueue.lua')
GET_STOCK_AND_PENDING_SCRIPT = load_script('get_stock_and_pending.lua')
