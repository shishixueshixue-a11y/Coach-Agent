"""HTTP 层依赖集合：数据库会话、当前教练。

路由统一从这里 import 依赖，而不是直接 import app.db.session。
这样 M3 加鉴权时，只需在 deps 里加 get_current_coach，所有路由不用改 import。
"""

from app.db.session import get_db

__all__ = ["get_db"]
