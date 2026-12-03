"""课程接口：增删改查 + 确认 + 完成。"""

from __future__ import annotations

from datetime import date as date_type

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.models import Lesson
from app.schemas.lesson import LessonCreate, LessonOut, LessonUpdate
from app.services.lesson_service import LessonService

router = APIRouter(prefix="/lessons", tags=["lessons"])


@router.post("", response_model=LessonOut, status_code=201)
def create_lesson(
    payload: LessonCreate,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Lesson:
    lesson = LessonService(db).create(
        coach_id,
        student_id=payload.student_id,
        lesson_type=payload.type,
        start_at=payload.start_at,
        end_at=payload.end_at,
        duration_minutes=payload.duration_minutes,
        address=payload.address,
        lng=payload.lng,
        lat=payload.lat,
    )
    db.commit()
    return lesson


@router.get("", response_model=list[LessonOut])
def list_lessons(
    day: date_type | None = Query(None, alias="date", description="按日期筛，如 2026-12-01"),
    date_from: date_type | None = Query(None, description="范围起点（含），月视图用"),
    date_to: date_type | None = Query(None, description="范围终点（含），月视图用"),
    student_id: int | None = None,
    status: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> list[Lesson]:
    return LessonService(db).search(
        coach_id,
        day=day,
        date_from=date_from,
        date_to=date_to,
        student_id=student_id,
        status=status,
        limit=limit,
        offset=offset,
    )


@router.patch("/{lesson_id}", response_model=LessonOut)
def update_lesson(
    lesson_id: int,
    payload: LessonUpdate,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Lesson:
    patch = payload.model_dump(exclude_unset=True)
    lesson = LessonService(db).update(coach_id, lesson_id, **patch)
    db.commit()
    return lesson


@router.post("/{lesson_id}/confirm", response_model=LessonOut)
def confirm_lesson(
    lesson_id: int,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Lesson:
    """模拟学员回执（Day 6 由短信回调改走同一条 service）。"""
    lesson = LessonService(db).confirm(coach_id, lesson_id)
    db.commit()
    return lesson


@router.post("/{lesson_id}/complete", response_model=LessonOut)
def complete_lesson(
    lesson_id: int,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Lesson:
    lesson = LessonService(db).complete(coach_id, lesson_id)
    db.commit()
    return lesson


@router.post("/{lesson_id}/restore", response_model=LessonOut)
def restore_lesson(
    lesson_id: int,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Lesson:
    """撤销删除：把刚删掉（软删）的课程恢复成待确认。"""
    lesson = LessonService(db).restore(coach_id, lesson_id)
    db.commit()
    return lesson


@router.delete("/{lesson_id}", response_model=LessonOut)
def delete_lesson(
    lesson_id: int,
    force: bool = Query(False, description="删除已确认课程时必须显式传 true"),
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Lesson:
    lesson = LessonService(db).delete(coach_id, lesson_id, force=force)
    db.commit()
    return lesson
