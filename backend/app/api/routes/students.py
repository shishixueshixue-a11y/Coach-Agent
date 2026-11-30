"""学员接口。业务规则全在 StudentService，这里只做协议转换。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.models import Student
from app.schemas.student import (
    AdjustMinutesRequest,
    StudentCreate,
    StudentOut,
    StudentStatusUpdate,
    StudentUpdate,
)
from app.services.student_service import StudentService

router = APIRouter(prefix="/students", tags=["students"])


@router.post("", response_model=StudentOut, status_code=201)
def create_student(
    payload: StudentCreate,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Student:
    student = StudentService(db).create(coach_id, **payload.model_dump())
    db.commit()
    return student


@router.get("", response_model=list[StudentOut])
def list_students(
    q: str | None = Query(None, description="姓名模糊匹配，或手机号精确匹配"),
    status: str | None = Query(None, description="active / paused / graduated / deleted"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> list[Student]:
    return StudentService(db).search(coach_id, keyword=q, status=status, limit=limit, offset=offset)


@router.get("/{student_id}", response_model=StudentOut)
def get_student(
    student_id: int,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Student:
    return StudentService(db).get(coach_id, student_id)


@router.patch("/{student_id}", response_model=StudentOut)
def update_student(
    student_id: int,
    payload: StudentUpdate,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Student:
    patch = payload.model_dump(exclude_unset=True)
    student = StudentService(db).update(coach_id, student_id, **patch)
    db.commit()
    return student


@router.patch("/{student_id}/status", response_model=StudentOut)
def change_status(
    student_id: int,
    payload: StudentStatusUpdate,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Student:
    student = StudentService(db).change_status(coach_id, student_id, payload.status)
    db.commit()
    return student


@router.post("/{student_id}/adjust-minutes", response_model=StudentOut)
def adjust_minutes(
    student_id: int,
    payload: AdjustMinutesRequest,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> Student:
    """手工修正课时（会写审计日志，与课程自动累加分开）。"""
    student = StudentService(db).adjust_minutes(
        coach_id,
        student_id,
        driving_delta=payload.driving_delta,
        work_delta=payload.work_delta,
        reason=payload.reason,
    )
    db.commit()
    return student
