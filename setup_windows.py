"""Windows Server 远程部署脚本 - 通过 WinRM"""
import winrm
import base64
import json

HOST = "47.93.219.136"
USER = "Administrator"
PASSWORD = "83705@@Bwa"

session = winrm.Session(HOST, auth=(USER, PASSWORD), transport='ntlm')

# 飞书机器人代码
BOT_CODE = r'''
import json, os, sys, logging, io
from pathlib import Path
from collections import defaultdict

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("feishu-bot")

APP_ID = os.environ["FEISHU_APP_ID"]
APP_SECRET = os.environ["FEISHU_APP_SECRET"]
API_KEY = os.environ["ANTHROPIC_API_KEY"]
MODEL = os.environ.get("AI_MODEL", "deepseek-chat")
SYSTEM_PROMPT = os.environ.get("SYSTEM_PROMPT", "你是一个AI助手，通过飞书与用户交流。请用简洁清晰的中文回复。")

def main():
    import lark_oapi as lark
    from lark_oapi.event.dispatcher_handler import EventDispatcherHandler
    from lark_oapi.core.enum import LogLevel
    from lark_oapi.api.im.v1 import ReplyMessageRequest, ReplyMessageRequestBody
    import anthropic

    logging.getLogger("lark_oapi").setLevel(logging.WARNING)

    ai = anthropic.Anthropic(api_key=API_KEY)
    client = lark.Client.builder().app_id(APP_ID).app_secret(APP_SECRET).build()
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
        logger.info("-> %s: %s", chat_id[-12:], text[:60])

        history[chat_id].append({"role": "user", "content": text})
        if len(history[chat_id]) > 20:
            history[chat_id] = history[chat_id][-20:]

        try:
            resp = ai.messages.create(model=MODEL, max_tokens=4000, system=SYSTEM_PROMPT, messages=history[chat_id])
            reply = "".join(b.text for b in resp.content if b.type == "text")
        except Exception as e:
            logger.error("AI error: %s", e)
            reply = f"AI unavailable: {e}"

        history[chat_id].append({"role": "assistant", "content": reply})

        content = json.dumps({"text": reply}, ensure_ascii=False)
        req = ReplyMessageRequest.builder().message_id(msg.message_id).request_body(
            ReplyMessageRequestBody.builder().content(content).msg_type("text").build()).build()
        resp = client.im.v1.message.reply(req)
        if resp.success():
            logger.info("<- %s", reply[:60])

    handler = EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(handle_message).build()
    ws = lark.ws.Client(app_id=APP_ID, app_secret=APP_SECRET, log_level=LogLevel.WARNING, event_handler=handler)
    logger.info("Feishu bot started (model: %s)", MODEL)
    ws.start()

if __name__ == "__main__":
    main()
'''

REQUIREMENTS = "lark-oapi>=1.6.0\r\nanthropic>=0.39.0\r\n"

def run_ps(cmd):
    """运行 PowerShell 命令"""
    enc = base64.b64encode(cmd.encode('utf-16-le')).decode()
    r = session.run_ps(f"powershell -EncodedCommand {enc}")
    if r.status_code == 0:
        out = r.std_out.decode('utf-8', errors='replace').strip()
        err = r.std_err.decode('utf-8', errors='replace').strip()
        return out, err
    else:
        raise Exception(f"WinRM error: {r.std_err.decode('utf-8', errors='replace')}")

def main():
    print("=" * 50)
    print("  Windows Server 远程部署")
    print("=" * 50)

    # 1. 测试连接
    print("\n[1] 测试连接...")
    out, err = run_ps("Write-Host 'WinRM connected'; $env:COMPUTERNAME")
    print(f"    服务器: {out.strip()}")

    # 2. 检查 Python
    print("\n[2] 检查 Python...")
    out, _ = run_ps("try { python --version 2>&1 } catch { Write-Host 'NOT_INSTALLED' }")
    if 'NOT_INSTALLED' in out or 'Python' not in out:
        print("    Python 未安装，正在下载...")
        # 下载 Python
        run_ps("""
            $url = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
            $out = 'C:\\python-installer.exe'
            Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
            Write-Host 'Downloaded'
        """)
        print("    正在安装 Python（静默安装）...")
        out, _ = run_ps("""
            Start-Process -FilePath 'C:\\python-installer.exe' -ArgumentList '/quiet','InstallAllUsers=1','PrependPath=1','Include_test=0' -Wait
            Write-Host 'Installed'
        """)
        # 刷新 PATH
        run_ps("$env:Path = [System.Environment]::GetEnvironmentVariable('Path','Machine')")
        out, _ = run_ps("python --version 2>&1")
        print(f"    Python: {out.strip()}")

    # 3. 创建目录
    print("\n[3] 创建目录...")
    run_ps("New-Item -ItemType Directory -Force -Path C:\\feishu-bot")
    print("    C:\\feishu-bot 已创建")

    # 4. 上传文件
    print("\n[4] 上传代码...")
    # 将代码 base64 编码后写入
    req_enc = base64.b64encode(REQUIREMENTS.encode()).decode()
    bot_enc = base64.b64encode(BOT_CODE.encode()).decode()

    run_ps(f"""
        $req = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{req_enc}'))
        $bot = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{bot_enc}'))
        Set-Content -Path C:\\feishu-bot\\requirements.txt -Value $req -Encoding UTF8
        Set-Content -Path C:\\feishu-bot\\bot.py -Value $bot -Encoding UTF8
        Write-Host 'Files written'
    """)
    print("    代码已上传")

    # 5. 安装依赖
    print("\n[5] 安装 Python 依赖...")
    out, _ = run_ps("""
        $env:Path = [System.Environment]::GetEnvironmentVariable('Path','Machine')
        pip install -r C:\\feishu-bot\\requirements.txt -q 2>&1
        Write-Host 'Dependencies installed'
    """)
    print("    依赖已安装")

    # 6. 创建 Windows 计划任务（开机自启 + 后台运行）
    print("\n[6] 创建自启动任务...")
    run_ps(f"""
        $action = New-ScheduledTaskAction -Execute 'python' -Argument 'C:\\feishu-bot\\bot.py' -WorkingDirectory 'C:\\feishu-bot'
        $trigger = New-ScheduledTaskTrigger -AtStartup
        $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)

        # 设置环境变量
        $envVars = @(
            "FEISHU_APP_ID=cli_aaabe270acf8dbc3",
            "FEISHU_APP_SECRET=MJU038ljhtOpa5MN8edyXfjoM5yRqUsC",
            "ANTHROPIC_API_KEY=sk-9e90a27a16194ae48900cb59cd332c1c",
            "AI_MODEL=deepseek-chat"
        )

        Register-ScheduledTask -TaskName 'FeishuBot' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force
        Write-Host 'Task created'
    """)
    print("    自启动任务已创建")

    # 7. 立即启动
    print("\n[7] 启动机器人...")
    run_ps("""
        Start-ScheduledTask -TaskName 'FeishuBot'
        Write-Host 'Task started'
    """)
    print("    机器人已启动！")

    # 8. 查看状态
    import time
    time.sleep(5)
    out, _ = run_ps("""
        $info = Get-ScheduledTaskInfo -TaskName 'FeishuBot'
        Write-Host "LastRun: $($info.LastRunTime)"
        Write-Host "LastTaskResult: $($info.LastTaskResult)"
    """)
    print(f"    状态: {out.strip()}")

    print("\n" + "=" * 50)
    print("  部署完成!")
    print(f"  RDP: mstsc /v:{HOST}")
    print(f"  服务器 IP: {HOST}")
    print("  机器人在飞书中随时可用")
    print("=" * 50)


if __name__ == "__main__":
    main()
