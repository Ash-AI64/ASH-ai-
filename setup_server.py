"""阿里云服务器自动部署脚本"""
import paramiko
import os
import time

HOST = "47.93.219.136"
USER = "root"
PASSWORD = "83705@@Bwa"

# 飞书机器人代码（去除敏感信息，用环境变量）
BOT_CODE = r'''
import json, os, sys, logging, io
from pathlib import Path
from collections import defaultdict

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("feishu-bot")

# 从环境变量读取配置
APP_ID = os.environ["FEISHU_APP_ID"]
APP_SECRET = os.environ["FEISHU_APP_SECRET"]
API_KEY = os.environ["ANTHROPIC_API_KEY"]
MODEL = os.environ.get("AI_MODEL", "deepseek-chat")
SYSTEM_PROMPT = os.environ.get("SYSTEM_PROMPT", "你是一个AI助手，通过飞书与用户交流。请用简洁清晰的中文回复。")

def setup_ai():
    import anthropic
    client = anthropic.Anthropic(api_key=API_KEY)
    return client

def main():
    import lark_oapi as lark
    from lark_oapi.event.dispatcher_handler import EventDispatcherHandler
    from lark_oapi.core.enum import LogLevel
    from lark_oapi.api.im.v1 import ReplyMessageRequest, ReplyMessageRequestBody

    # 抑制飞书SDK日志
    logging.getLogger("lark_oapi").setLevel(logging.WARNING)

    client = lark.Client.builder().app_id(APP_ID).app_secret(APP_SECRET).build()
    ai = setup_ai()
    history = defaultdict(list)

    def handle_message(event):
        msg = event.event.message
        if msg.message_type != "text":
            return
        try:
            text = json.loads(msg.content).get("text", "").strip()
        except:
            return
        if not text:
            return

        chat_id = msg.chat_id
        logger.info("-> %s [%s]", msg.chat_id[-12:], text[:60])

        history[chat_id].append({"role": "user", "content": text})
        if len(history[chat_id]) > 20:
            history[chat_id] = history[chat_id][-20:]

        try:
            resp = ai.messages.create(model=MODEL, max_tokens=4000, system=SYSTEM_PROMPT, messages=history[chat_id])
            reply = "".join(b.text for b in resp.content if b.type == "text")
        except Exception as e:
            logger.error("AI error: %s", e)
            reply = f"AI服务不可用: {e}"

        history[chat_id].append({"role": "assistant", "content": reply})

        content = json.dumps({"text": reply}, ensure_ascii=False)
        req = ReplyMessageRequest.builder().message_id(msg.message_id).request_body(
            ReplyMessageRequestBody.builder().content(content).msg_type("text").build()).build()
        resp = client.im.v1.message.reply(req)
        if resp.success():
            logger.info("<- %s", reply[:60])
        else:
            logger.error("回复失败: %s %s", resp.code, resp.msg)

    handler = EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(handle_message).build()
    ws = lark.ws.Client(app_id=APP_ID, app_secret=APP_SECRET, log_level=LogLevel.WARNING, event_handler=handler)

    logger.info("飞书机器人已启动 (模型: %s)", MODEL)
    ws.start()

if __name__ == "__main__":
    main()
'''

REQUIREMENTS = """lark-oapi>=1.6.0
anthropic>=0.39.0
"""


def run_cmd(ssh, cmd, sudo=False):
    if sudo:
        cmd = f"echo '{PASSWORD}' | sudo -S {cmd}"
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=60)
    out = stdout.read().decode()
    err = stderr.read().decode()
    return out, err


def main():
    print(f"连接到 {HOST}...")
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)
    print("已连接!")

    # 1. 更新系统 + 安装 Python3
    print("\n[1] 检查环境...")
    out, _ = run_cmd(ssh, "python3 --version 2>&1 || python --version 2>&1")
    print(f"    Python: {out.strip()}")

    out, _ = run_cmd(ssh, "pip3 --version 2>&1 || pip --version 2>&1")
    print(f"    pip: {out.strip()}")

    # 2. 创建目录
    print("\n[2] 创建应用目录...")
    run_cmd(ssh, "mkdir -p /opt/feishu-bot")
    print("    已创建 /opt/feishu-bot")

    # 3. 上传文件
    print("\n[3] 上传代码...")
    sftp = ssh.open_sftp()

    # requirements.txt
    with sftp.file("/opt/feishu-bot/requirements.txt", "w") as f:
        f.write(REQUIREMENTS)

    # bot.py
    with sftp.file("/opt/feishu-bot/bot.py", "w") as f:
        f.write(BOT_CODE)

    sftp.close()
    print("    已上传")

    # 4. 安装依赖
    print("\n[4] 安装 Python 依赖...")
    out, err = run_cmd(ssh, "cd /opt/feishu-bot && pip3 install -r requirements.txt -q 2>&1")
    if err:
        print(f"    {err[:200]}")
    print("    完成")

    # 5. 创建 systemd 服务（开机自启+后台运行）
    print("\n[5] 创建 systemd 服务...")
    service = f"""[Unit]
Description=Feishu AI Bot
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/feishu-bot
Environment=FEISHU_APP_ID=cli_aaabe270acf8dbc3
Environment=FEISHU_APP_SECRET=MJU038ljhtOpa5MN8edyXfjoM5yRqUsC
Environment=ANTHROPIC_API_KEY=sk-9e90a27a16194ae48900cb59cd332c1c
Environment=AI_MODEL=deepseek-chat
ExecStart=python3 /opt/feishu-bot/bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
"""

    sftp2 = ssh.open_sftp()
    with sftp2.file("/etc/systemd/system/feishu-bot.service", "w") as f:
        f.write(service)
    sftp2.close()

    run_cmd(ssh, "systemctl daemon-reload")
    run_cmd(ssh, "systemctl enable feishu-bot")
    print("    服务已创建，开机自启已启用")

    # 6. 启动服务
    print("\n[6] 启动机器人...")
    run_cmd(ssh, "systemctl restart feishu-bot")
    time.sleep(3)

    # 7. 检查状态
    out, _ = run_cmd(ssh, "systemctl status feishu-bot --no-pager -l")
    print(f"\n    状态:\n{out[:500]}")

    # 8. 查看日志
    out, _ = run_cmd(ssh, "journalctl -u feishu-bot --no-pager -n 10")
    print(f"    日志:\n{out[:500]}")

    ssh.close()
    print("\n" + "=" * 50)
    print("  部署完成!")
    print(f"  SSH: ssh root@{HOST}")
    print(f"  查看日志: ssh root@{HOST} 'journalctl -u feishu-bot -f'")
    print("=" * 50)


if __name__ == "__main__":
    main()
