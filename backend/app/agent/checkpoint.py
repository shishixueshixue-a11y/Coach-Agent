"""检查点（断点恢复）。

作用：教练在"确认卡片"上还没点确认就刷新了页面 / 服务重启，回来还能继续同一轮对话。
默认内存检查点（够本地开发与测试）；设 `AGENT_CHECKPOINTER=postgres` 后写 Postgres，
服务重启也不丢 —— 手册要求的"断点恢复"就是这一层。
"""

from __future__ import annotations

import atexit
import logging

from langgraph.checkpoint.memory import MemorySaver

from app.config import get_settings

logger = logging.getLogger(__name__)

_saver = None
# PostgresSaver.from_conn_string() 是生成器上下文管理器：不长期持有它，
# 函数返回后生成器被回收，with 块退出，连接立刻关闭 —— 之后的每次
# graph.invoke 都写不进检查点。这里保存 cm，进程退出时再关。
_saver_cm = None


def _close_postgres_saver() -> None:
    global _saver_cm
    if _saver_cm is not None:
        try:
            _saver_cm.__exit__(None, None, None)
        except Exception:  # noqa: BLE001 - 退出阶段不再抛
            pass
        _saver_cm = None


atexit.register(_close_postgres_saver)


def get_checkpointer():  # noqa: ANN201
    global _saver, _saver_cm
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
            _saver_cm = context
            _saver = saver
            logger.info("Agent 检查点：Postgres（断点可跨重启恢复）")
            return _saver
        except Exception as exc:  # noqa: BLE001
            logger.warning("Postgres 检查点初始化失败，退回内存（重启会丢确认状态）：%s", exc)

    _saver = MemorySaver()
    logger.info("Agent 检查点：内存（进程重启后确认状态会丢）")
    return _saver
