"""检查点（断点恢复）。

作用：教练在"确认卡片"上还没点确认就刷新了页面 / 服务重启，回来还能继续同一轮对话。
默认内存检查点（够本地开发与测试）；设 `AGENT_CHECKPOINTER=postgres` 后写 Postgres，
服务重启也不丢 —— 手册要求的"断点恢复"就是这一层。
"""

from __future__ import annotations

import logging

from langgraph.checkpoint.memory import MemorySaver

from app.config import get_settings

logger = logging.getLogger(__name__)

_saver = None


def get_checkpointer():  # noqa: ANN201
    global _saver
    if _saver is not None:
        return _saver

    settings = get_settings()
    mode = getattr(settings, "agent_checkpointer", "memory")

    if mode == "postgres":
        try:
            from langgraph.checkpoint.postgres import PostgresSaver

            dsn = settings.database_url.replace("postgresql+psycopg://", "postgresql://")
            context = PostgresSaver.from_conn_string(dsn)
            saver = context.__enter__()
            saver.setup()
            _saver = saver
            logger.info("Agent 检查点：Postgres（断点可跨重启恢复）")
            return _saver
        except Exception as exc:  # noqa: BLE001
            logger.warning("Postgres 检查点初始化失败，退回内存（重启会丢确认状态）：%s", exc)

    _saver = MemorySaver()
    logger.info("Agent 检查点：内存（进程重启后确认状态会丢）")
    return _saver
