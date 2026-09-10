#!/bin/bash
# ============================================================
#  WhrSeckill 后端容器启动入口
#  职责：等待 MySQL 就绪 → 迁移 → 种子(幂等) → 收集静态 → 启动 Gunicorn
#  说明：容器主进程由此脚本 exec 接管，保证 Gunicorn 是 PID 1，
#        收到 SIGTERM 能正确优雅退出（Docker stop 不卡 10s）。
# ============================================================
set -e

echo "==> Waiting for MySQL..."
for i in $(seq 1 30); do
    python -c "
import socket
s = socket.socket()
try:
    s.connect(('${DB_HOST:-db}', ${DB_PORT:-3306}))
    print('MySQL is ready!')
    exit(0)
except Exception:
    exit(1)
finally:
    s.close()
" 2>/dev/null && break
    echo "  attempt $i/30, retrying in 2s..."
    sleep 2
done

echo "==> Running database migrations..."
python manage.py migrate --noinput

echo "==> Loading seed data (idempotent, skipped if already seeded)..."
# 种子脚本自带 SECKILL_SEED_FORCE 守卫，重复运行安全；
# 即便异常也 || 吞掉，绝不阻塞后端启动。
python deploy/seed/seed_data.py || echo "  (seed load skipped)"

echo "==> Collecting static files..."
python manage.py collectstatic --noinput || echo "  (collectstatic skipped)"

echo "==> Starting Gunicorn..."
exec gunicorn whrseckill.wsgi:application \
    --config /app/gunicorn.conf.py
