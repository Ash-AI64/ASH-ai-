#!/usr/bin/env python3
"""
飞书机器人 + AI 桥接程序
通过飞书 WebSocket 长连接接收消息，调用 AI API 自动回复。

前置步骤（需要在飞书开放平台操作一次）:
    1. 打开 https://open.feishu.cn 创建企业自建应用
    2. 进入「添加应用能力」-> 开启「机器人」
    3. 在「凭证与基础信息」获取 App ID 和 App Secret
    4. 在「权限管理」中添加权限: im:message:read, im:message:send
    5. 发布应用（仅企业内部可见）
    6. 在飞书中搜索机器人名称并打开对话

使用:
    1. 在 config.json 中填入 App ID 和 App Secret
    2. 在 .env 中填入 ANTHROPIC_API_KEY
    3. 运行: python bot.py
"""

import json
import os
import sys
import logging
import io
from pathlib import Path
from collections import defaultdict

SCRIPT_DIR = Path(__file__).parent


# ============ 日志 ============

def setup_logging():
    log_dir = SCRIPT_DIR / "logs"
    log_dir.mkdir(exist_ok=True)
    utf8_stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
        handlers=[
            logging.FileHandler(log_dir / "bot.log", encoding="utf-8"),
            logging.StreamHandler(utf8_stdout),
        ],
    )
    logger = logging.getLogger("feishu-bot")
    # 抑制飞书 SDK 的调试日志
    logging.getLogger("lark_oapi").setLevel(logging.WARNING)
    return logger


logger = setup_logging()


# ============ 配置 ============

def load_config():
    with open(SCRIPT_DIR / "config.json", "r", encoding="utf-8") as f:
        return json.load(f)


def load_api_key():
    env_file = SCRIPT_DIR / ".env"
    if env_file.exists():
        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and "=" in line and not line.startswith("#"):
                    k, _, v = line.partition("=")
                    if k.strip() == "ANTHROPIC_API_KEY" and v.strip():
                        os.environ["ANTHROPIC_API_KEY"] = v.strip().strip("\"'")
                        return os.environ["ANTHROPIC_API_KEY"]
    key = os.getenv("ANTHROPIC_API_KEY")
    if key:
        return key
    logger.error("未找到 ANTHROPIC_API_KEY，请在 .env 文件中设置")
    sys.exit(1)


# ============ AI 客户端 ============

class AIClient:
    def __init__(self, config):
        api_key = load_api_key()
        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = config.get("model", "deepseek-chat")
        self.max_tokens = config.get("max_tokens", 4000)
        self.system_prompt = config.get("system_prompt",
            "你是一个AI助手，通过飞书与用户交流。请用简洁清晰的中文回复。")
        logger.info("AI 客户端就绪 (模型: %s)", self.model)

    def chat(self, history: list) -> str:
        messages = [{"role": m["role"], "content": m["content"]} for m in history]
        logger.info("调用 AI (上下文 %d 条)...", len(messages))
        response = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=self.system_prompt,
            messages=messages,
        )
        return "".join(b.text for b in response.content if b.type == "text")


# ============ 飞书机器人 ============

class FeishuBot:
    def __init__(self, config):
        self.config = config
        # 优先从环境变量读取敏感信息（云端部署），fallback 到 config.json（本地开发）
        self.app_id = os.getenv("FEISHU_APP_ID") or config["app_id"]
        self.app_secret = os.getenv("FEISHU_APP_SECRET") or config["app_secret"]
        self.max_context = config.get("max_context", 10)

        self.ai = None
        self.client = None
        self.history = defaultdict(list)  # chat_id -> [{"role":..., "content":...}]

    def init(self) -> bool:
        if self.app_id == "你的飞书AppID" or "你的" in self.app_id:
            logger.error("请先在 config.json 中填写飞书 App ID 和 App Secret")
            logger.error("获取方式: https://open.feishu.cn -> 创建应用 -> 凭证与基础信息")
            return False

        import lark_oapi as lark
        self.lark = lark

        self.client = lark.Client.builder() \
            .app_id(self.app_id) \
            .app_secret(self.app_secret) \
            .build()
        logger.info("飞书 API 客户端就绪")
        return True

    def handle_message(self, event):
        """处理 im.message.receive_v1 事件"""
        msg = event.event.message
        sender = event.event.sender

        # 只处理文本消息
        if msg.message_type != "text":
            logger.debug("跳过非文本消息: %s", msg.message_type)
            return

        # 解析消息内容: {"text":"..."}
        try:
            content_json = json.loads(msg.content)
            text = content_json.get("text", "").strip()
        except:
            return

        if not text:
            return

        chat_id = msg.chat_id
        message_id = msg.message_id
        sender_id = sender.sender_id.id if hasattr(sender.sender_id, 'id') else str(sender.sender_id)

        logger.info("-> [%s]: %s", sender_id[:20], text[:60])

        # 更新对话历史
        self.history[chat_id].append({"role": "user", "content": text})
        limit = self.max_context * 2
        if len(self.history[chat_id]) > limit:
            self.history[chat_id] = self.history[chat_id][-limit:]

        # 调用 AI
        try:
            reply = self.ai.chat(self.history[chat_id])
        except Exception as e:
            logger.error("AI 调用失败: %s", e)
            reply = f"[!] AI 暂时不可用: {e}"

        self.history[chat_id].append({"role": "assistant", "content": reply})

        # 回复消息
        self._reply(message_id, reply)

    def _reply(self, message_id: str, text: str):
        content = json.dumps({"text": text}, ensure_ascii=False)

        from lark_oapi.api.im.v1 import ReplyMessageRequest, ReplyMessageRequestBody

        request = ReplyMessageRequest.builder() \
            .message_id(message_id) \
            .request_body(
                ReplyMessageRequestBody.builder()
                .content(content)
                .msg_type("text")
                .build()
            ).build()

        try:
            response = self.client.im.v1.message.reply(request)
            if response.success():
                logger.info("<- 回复: %s", text[:80])
            else:
                logger.error("<- 回复失败: code=%s msg=%s", response.code, response.msg)
        except Exception as e:
            logger.error("<- 回复异常: %s", e)

    def run(self):
        logger.info("=" * 50)
        logger.info("  飞书 <-> AI 桥接程序")
        logger.info("  App ID: %s", self.app_id[:10] + "..." if len(self.app_id) > 10 else self.app_id)
        logger.info("  模型: %s", self.config.get("model", "deepseek-chat"))
        logger.info("=" * 50)

        if not self.init():
            return

        self.ai = AIClient(self.config)

        # 构建事件处理器
        from lark_oapi.event.dispatcher_handler import EventDispatcherHandler

        event_handler = EventDispatcherHandler.builder("", "") \
            .register_p2_im_message_receive_v1(lambda e: self.handle_message(e)) \
            .build()

        # 启动 WebSocket 长连接
        logger.info("正在建立 WebSocket 连接...")
        from lark_oapi.core.enum import LogLevel
        ws_client = self.lark.ws.Client(
            app_id=self.app_id,
            app_secret=self.app_secret,
            log_level=LogLevel.WARNING,
            event_handler=event_handler,
        )

        logger.info("飞书机器人已启动，等待消息...")
        logger.info("在飞书中搜索机器人并发送消息即可对话！")
        logger.info("按 Ctrl+C 停止")

        try:
            ws_client.start()
        except KeyboardInterrupt:
            logger.info("正在停止...")
        except Exception as e:
            logger.error("运行异常: %s", e)
            raise

        logger.info("飞书机器人已停止")


def main():
    config = load_config()
    bot = FeishuBot(config)
    bot.run()


if __name__ == "__main__":
    main()
