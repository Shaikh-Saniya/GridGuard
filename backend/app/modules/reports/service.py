import csv
import os
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.maintenance.service import MaintenanceRecommendationService
from app.modules.replay.active_state import build_replay_snapshot, get_active_replay_run
from app.modules.reports.models import Report
from app.modules.telemetry.models import SensorReading
from app.modules.thermal_stress.service import ThermalStressService


class ReportService:
    @staticmethod
    def generate_report(db: Session, report_type: str, title: str, date_range: str, format_type: str = "pdf") -> Report:
        # Generated artefacts live in a runtime output directory, never inside
        # the application source tree.
        output_dir = settings.REPORTS_OUTPUT_DIR
        os.makedirs(output_dir, exist_ok=True)
        file_filename = f"report_{report_type.lower()}_{int(datetime.utcnow().timestamp())}.{format_type}"
        file_path = os.path.join(output_dir, file_filename)

        # Query summary telemetry metrics from active replay if present, else SensorReading
        replay_run = get_active_replay_run(db)
        if replay_run is not None:
            snap = build_replay_snapshot(db, replay_run)
            pts = snap["valid_points"]
            avg_temp = round(sum(p["oti"] for p in pts) / len(pts), 1) if pts else snap["oti"]
            max_temp = round(max((p["oti"] for p in pts), default=snap["oti"]), 1)
            avg_ambient = round(sum(p["ati"] for p in pts) / len(pts), 1) if pts else snap["ati"]
            max_ambient = round(max((p["ati"] for p in pts), default=snap["ati"]), 1)
            avg_curr = round(sum(p["current"] for p in pts) / len(pts), 1) if pts else snap["current"]
            max_curr = round(max((p["current"] for p in pts), default=snap["current"]), 1)
            avg_stress = round(sum(p["thermal_stress_index"] for p in pts) / len(pts), 2) if pts else snap["thermal_stress_index"]
            max_stress = round(max((p["thermal_stress_index"] for p in pts), default=snap["thermal_stress_index"]), 2)
            stress_label = snap["thermal_stress_level"]
            avg_vib = 0.0
            max_vib = 0.0
            maint_eval = MaintenanceRecommendationService.evaluate(
                sensor_data={
                    "temperature": snap["oti"],
                    "ambient_temperature": snap["ati"],
                    "vibration": 0.0,
                    "current": snap["current"],
                    "voltage": snap["voltage"],
                },
                thermal_stress=snap["thermal_stress_index"],
                is_anomaly=snap["is_anomaly"],
                health_score=snap["health_score"],
                reconstruction_error=snap["layer2_score"],
                threshold=snap["layer2_threshold"],
                dominant_signal=snap["dominant_signal"],
                enso_active=snap["ati"] >= 35.0,
            )
            recommendations = maint_eval["recommended_actions"]
            case_label = f"Replay {snap['case_id']} ({snap['replay_status']}, Health {snap['health_score']}/100)"
        else:
            readings = db.query(SensorReading).order_by(SensorReading.timestamp.desc()).limit(100).all()
            avg_temp = round(sum(r.temperature for r in readings) / len(readings), 1) if readings else 0.0
            max_temp = max((r.temperature for r in readings), default=0.0)
            avg_ambient = round(sum((r.ambient_temperature or 25.0) for r in readings) / len(readings), 1) if readings else 25.0
            max_ambient = max(((r.ambient_temperature or 25.0) for r in readings), default=25.0)
            avg_vib = round(sum(r.vibration for r in readings) / len(readings), 2) if readings else 0.0
            max_vib = max((r.vibration for r in readings), default=0.0)
            avg_curr = round(sum(r.current for r in readings) / len(readings), 1) if readings else 0.0
            max_curr = round(max((r.current for r in readings), default=0.0), 1)
            stress_values = [
                ThermalStressService.calculate_stress_index(
                    r.temperature,
                    r.ambient_temperature if r.ambient_temperature is not None else 32.7,
                )
                for r in readings
            ]
            avg_stress = round(sum(stress_values) / len(stress_values), 2) if stress_values else 0.0
            max_stress = round(max(stress_values, default=0.0), 2)
            stress_label = ThermalStressService.get_stress_level(max_stress)
            pts = []
            recommendations = [
                "Continue standard routine telemetry monitoring.",
                "Run a replay case to generate case-specific maintenance recommendations.",
            ]
            case_label = "Live / Stored Telemetry"

        if format_type.lower() == "pdf":
            doc = SimpleDocTemplate(file_path, pagesize=letter)
            styles = getSampleStyleSheet()
            story = []

            # Title
            title_style = ParagraphStyle(
                'ReportTitle',
                parent=styles['Heading1'],
                textColor=colors.HexColor('#0B0F19'),
                fontSize=20,
                spaceAfter=12
            )
            story.append(Paragraph(f"GridGuard AI - {title}", title_style))
            story.append(Paragraph(f"Source: {case_label} | Period: {date_range} | Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}", styles['Normal']))
            story.append(Spacer(1, 15))

            # Metric Summary Table
            table_data = [
                ["Metric", "Average Value", "Maximum Value", "Threshold Limit"],
                ["Transformer Oil Temp (°C)", f"{avg_temp} °C", f"{max_temp} °C", "45.0 / 50.0 °C"],
                ["Ambient Temp (°C)", f"{avg_ambient} °C", f"{max_ambient} °C", "42.0 °C"],
                ["Load Current (A)", f"{avg_curr} A", f"{max_curr} A", "150.0 A"],
                ["Thermal Stress Index", f"{avg_stress}", f"{max_stress} ({stress_label})", "0.67"],
            ]

            t = Table(table_data, colWidths=[150, 100, 100, 110])
            t.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E293B')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ]))
            story.append(t)
            story.append(Spacer(1, 20))

            # Recommendations section
            story.append(Paragraph("System Maintenance Recommendations:", styles['Heading2']))
            for idx, rec in enumerate(recommendations, 1):
                story.append(Paragraph(f"{idx}. {rec}", styles['Normal']))

            doc.build(story)

        else:
            # CSV generation
            with open(file_path, mode='w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(["Timestamp", "Oil Temp (°C)", "Ambient Temp (°C)", "Current (A)", "Voltage (V)"])
                if replay_run is not None:
                    for p in pts:
                        writer.writerow([p["source_timestamp"], p["oti"], p["ati"], p["current"], p["voltage"]])
                else:
                    for r in readings:
                        writer.writerow([r.timestamp.isoformat(), r.temperature, r.ambient_temperature, r.current, r.voltage])

        report = Report(
            title=title,
            report_type=report_type,
            date_range=date_range,
            file_format=format_type,
            file_path=file_path,
            generated_at=datetime.utcnow()
        )
        db.add(report)
        db.commit()
        db.refresh(report)
        return report
