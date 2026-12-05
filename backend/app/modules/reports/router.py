
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.reports.models import Report
from app.modules.reports.repository import ReportRepository
from app.modules.reports.schemas import ReportCreate, ReportResponse
from app.modules.reports.service import ReportService

router = APIRouter(prefix="/reports", tags=["Reports System"])


@router.get("", response_model=list[ReportResponse])
def list_reports(db: Session = Depends(get_db)):
    """List stored reports.

    Reading the collection never generates PDF files. Reports are produced by
    an explicit ``POST`` or by the download endpoints.
    """
    return ReportRepository(db).list_recent()


@router.post("", response_model=ReportResponse)
def create_custom_report(req: ReportCreate, db: Session = Depends(get_db)):
    range_str = f"{req.from_date or 'May 01, 2025'} - {req.to_date or 'May 25, 2025'}"
    return ReportService.generate_report(
        db=db,
        report_type=req.report_type,
        title=req.title,
        date_range=range_str,
        format_type="pdf",
    )


def _get_or_generate(db: Session, report_type: str, title: str, date_range: str) -> Report:
    existing = ReportRepository(db).latest_of_type(report_type)
    if existing and existing.file_path:
        return existing
    return ReportService.generate_report(db, report_type, title, date_range, "pdf")


@router.get("/daily/download")
def download_daily_report(db: Session = Depends(get_db)):
    report = _get_or_generate(db, "DAILY", "Daily Health Report", "May 25, 2025")
    return FileResponse(
        path=report.file_path,
        media_type="application/pdf",
        filename="GridGuard_Daily_Report.pdf",
    )


@router.get("/weekly/download")
def download_weekly_report(db: Session = Depends(get_db)):
    report = _get_or_generate(
        db, "WEEKLY", "Weekly Analytics Report", "May 19 - May 25, 2025"
    )
    return FileResponse(
        path=report.file_path,
        media_type="application/pdf",
        filename="GridGuard_Weekly_Report.pdf",
    )


@router.get("/monthly/download")
def download_monthly_report(db: Session = Depends(get_db)):
    report = _get_or_generate(db, "MONTHLY", "Monthly Executive Report", "May 2025")
    return FileResponse(
        path=report.file_path,
        media_type="application/pdf",
        filename="GridGuard_Monthly_Report.pdf",
    )


@router.get("/{report_id}/download")
def download_report_by_id(report_id: str, db: Session = Depends(get_db)):
    report = ReportRepository(db).get(report_id)
    if not report or not report.file_path:
        raise HTTPException(status_code=404, detail="Report file not found")
    media = "application/pdf" if report.file_format == "pdf" else "text/csv"
    return FileResponse(
        path=report.file_path,
        media_type=media,
        filename=f"GridGuard_Report_{report.id}.{report.file_format}",
    )
