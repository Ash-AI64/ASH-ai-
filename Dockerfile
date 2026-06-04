FROM python:3.12-slim

WORKDIR /app

# 安装依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制代码
COPY . .

# Railway 会设置 PORT 环境变量，但飞书 bot 用 WebSocket，不需要 HTTP 端口
# 直接启动机器人
CMD ["python", "bot.py"]
