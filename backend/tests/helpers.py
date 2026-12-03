"""测试辅助：把测试事务里的 Session 包成"不会关闭"的上下文管理器。

工具内部用 `with session_factory() as db:`，直接传测试 Session 会在退出时 close 掉它；
包一层后只 flush 不 close，工具写的数据就留在同一个事务里，测试结束统一回滚。
"""

from __future__ import annotations


class NoCloseSession:
    def __init__(self, session) -> None:  # noqa: ANN001
        self.session = session

    def __enter__(self):  # noqa: ANN201
        return self.session

    def __exit__(self, *_exc) -> bool:  # noqa: ANN002
        self.session.flush()
        return False


def shared_session_factory(db):  # noqa: ANN001, ANN201
    return lambda: NoCloseSession(db)
