"""学员确认页：短信里的链接点开就是这里。

刻意用最朴素的 HTML：确认页是给学员用的一次性页面，不需要 SPA，
少一层构建就少一处线上风险。token 校验与状态回写都在 service 里。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import Notification
from app.services.errors import ConflictError
from app.services.lesson_service import CST
from app.services.notification_service import TokenError, confirm, verify_token

router = APIRouter(tags=["confirm"])

_STYLE = """
<style>
  body { font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
         background: #f6f7f9; margin: 0; padding: 40px 16px; color: #1f2328; }
  .card { max-width: 520px; margin: 0 auto; background: #fff; border-radius: 12px;
          padding: 28px 24px; box-shadow: 0 6px 24px rgba(0,0,0,.06); }
  h1 { font-size: 20px; margin: 0 0 16px; }
  dl { display: grid; grid-template-columns: 88px 1fr; gap: 10px 12px; margin: 0 0 24px; }
  dt { color: #6b7280; font-size: 14px; }
  dd { margin: 0; font-size: 15px; }
  button { width: 100%; padding: 12px; border: 0; border-radius: 8px; background: #2563eb;
           color: #fff; font-size: 16px; cursor: pointer; }
  button:disabled { background: #9ca3af; cursor: default; }
  .ok { color: #047857; }
  .bad { color: #b91c1c; }
  .tip { color: #6b7280; font-size: 13px; margin-top: 16px; }
</style>
"""


def _page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>{_STYLE}</head><body><div class="card">{body}</div></body></html>"""
    )


def _render_lesson(notification: Notification) -> str:
    lesson = notification.lesson
    student = lesson.student
    start = lesson.start_at.astimezone(CST)
    end = lesson.end_at.astimezone(CST)
    return f"""
    <h1>课程确认</h1>
    <dl>
      <dt>学员</dt><dd>{student.name if student else "-"}</dd>
      <dt>时间</dt><dd>{start:%Y-%m-%d %H:%M} - {end:%H:%M}</dd>
      <dt>地点</dt><dd>{lesson.address or "待定"}</dd>
      <dt>时长</dt><dd>{lesson.duration_minutes} 分钟</dd>
    </dl>
    <form method="post"><button type="submit">确认这节课程</button></form>
    <p class="tip">确认后教练会收到通知。如需改期，请直接联系教练。</p>
    """


@router.get("/confirm/{token}", response_class=HTMLResponse)
def confirm_page(token: str, db: Session = Depends(get_db)) -> HTMLResponse:
    try:
        notification = db.get(Notification, verify_token(token))
    except TokenError as exc:
        return _page("链接无效", f'<h1 class="bad">无法打开</h1><p>{exc}</p>')

    if notification is None:
        return _page("链接无效", '<h1 class="bad">无法打开</h1><p>通知记录不存在。</p>')

    if notification.confirmed_at is not None:
        return _page("已确认", '<h1 class="ok">这节课程已经确认过了</h1><p>无需重复操作。</p>')

    return _page("课程确认", _render_lesson(notification))


@router.post("/confirm/{token}", response_class=HTMLResponse)
def confirm_submit(token: str, db: Session = Depends(get_db)) -> HTMLResponse:
    try:
        notification = confirm(db, token)
        db.commit()
    except TokenError as exc:
        return _page("链接无效", f'<h1 class="bad">无法确认</h1><p>{exc}</p>')
    except ConflictError as exc:
        return _page("无法确认", f'<h1 class="bad">无法确认</h1><p>{exc.message}</p>')

    lesson = notification.lesson
    start = lesson.start_at.astimezone(CST)
    return _page(
        "已确认",
        f'<h1 class="ok">已确认，谢谢！</h1>'
        f"<p>{start:%Y年%m月%d日 %H:%M} 的课程已确认，教练会收到通知。</p>",
    )
