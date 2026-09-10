# ============================================================
#  WhrSeckill Docker 后端镜像
#  Python 3.11 + Django 4.2 + Gunicorn
#  清华镜像源 + ENTRYPOINT 启动脚本
# ============================================================
FROM python:3.11-slim

# 系统依赖（mysqlclient 编译需要）；使用清华镜像源加速 apt
RUN sed -i \
        -e 's|deb.debian.org|mirrors.tuna.tsinghua.edu.cn|g' \
        -e 's|security.debian.org|mirrors.tuna.tsinghua.edu.cn|g' \
        /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        default-libmysqlclient-dev \
        pkg-config \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

WORKDIR /app

# 先复制依赖文件，利用 Docker 缓存层
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt gunicorn

# 复制项目代码
COPY . /app/

# 复制部署脚本与 Gunicorn 配置
COPY deploy/entrypoint.sh /app/entrypoint.sh
COPY deploy/gunicorn.conf.py /app/gunicorn.conf.py
RUN chmod +x /app/entrypoint.sh

EXPOSE 8000

# 容器主进程由 entrypoint.sh 接管：等待 DB → migrate → seed → collectstatic → gunicorn
ENTRYPOINT ["/app/entrypoint.sh"]
