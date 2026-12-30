from __future__ import annotations

import csv
import io
import os
import secrets
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import qrcode
from flask import (
    Flask,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from PIL import Image, ImageDraw, ImageFont
from qrcode.image.svg import SvgPathImage

from database import STATUSES, connect, initialize_database, log_activity, pass_with_status, public_id, utc_now


DATABASE_PATH = Path(__file__).with_name("buspass.db")
PASS_FIELDS = ("student_usn", "route", "valid_from", "valid_until")


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def parse_iso_date(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Date must use YYYY-MM-DD format.")
    return parsed


def validate_pass(form: Any, pass_id: int | None = None) -> tuple[dict[str, str] | None, str | None]:
    student_usn = form.get("student_usn", "").strip()
    route = form.get("route", "").strip()
    valid_from_text = form.get("valid_from", "").strip()
    valid_until_text = form.get("valid_until", "").strip()

    if not all((student_usn, route, valid_from_text, valid_until_text)):
        return None, "Student USN, route, Valid From, and Valid Until are required."
    if len(student_usn) > 40 or len(route) > 100:
        return None, "Student USN must be 40 characters or fewer and route must be 100 characters or fewer."
    try:
        valid_from = parse_iso_date(valid_from_text)
        valid_until = parse_iso_date(valid_until_text)
    except ValueError:
        return None, "Enter valid dates in YYYY-MM-DD format."
    if valid_until < valid_from:
        return None, "Valid Until must be on or after Valid From."

    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    conflict = db.execute(
        """
        SELECT public_id FROM bus_passes
        WHERE lower(student_usn) = lower(?)
          AND valid_from <= ? AND valid_until >= ?
          AND (? IS NULL OR id != ?)
        LIMIT 1
        """,
        (student_usn, valid_until.isoformat(), valid_from.isoformat(), pass_id, pass_id),
    ).fetchone()
    if conflict:
        db.rollback()
        return None, f"This student already has an overlapping pass ({conflict['public_id']})."
    return {
        "student_usn": student_usn,
        "route": route,
        "valid_from": valid_from.isoformat(),
        "valid_until": valid_until.isoformat(),
    }, None


def _read_filters() -> tuple[str, str, str, str]:
    query = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    if status not in STATUSES:
        status = ""
    date_from = request.args.get("date_from", "").strip()
    date_until = request.args.get("date_until", "").strip()
    try:
        if date_from:
            parse_iso_date(date_from)
        if date_until:
            parse_iso_date(date_until)
        if date_from and date_until and date_from > date_until:
            raise ValueError("Date range start must not be after its end.")
    except ValueError as error:
        flash(str(error), "error")
        date_from = ""
        date_until = ""
    return query, status, date_from, date_until


def dashboard_context(
    query: str = "",
    selected_status: str = "",
    date_from: str = "",
    date_until: str = "",
) -> dict[str, Any]:
    db = get_db()
    today = date.today()
    raw_passes = db.execute("SELECT * FROM bus_passes ORDER BY id DESC").fetchall()
    all_passes = [pass_with_status(row, today) for row in raw_passes]
    counts = {status: sum(item["status"] == status for item in all_passes) for status in STATUSES}

    filtered_passes = [
        item
        for item in all_passes
        if (
            not query
            or query.casefold() in item["student_usn"].casefold()
            or query.casefold() in item["route"].casefold()
            or query.casefold() in item["public_id"].casefold()
        )
        and (not selected_status or item["status"] == selected_status)
        and (not date_from or item["valid_until"] >= date_from)
        and (not date_until or item["valid_from"] <= date_until)
    ]

    route_counts = Counter(item["route"] for item in all_passes)
    routes: dict[str, dict[str, Any]] = {}
    for item in all_passes:
        route_key = item["route"].casefold()
        route = routes.setdefault(
            route_key,
            {"name": item["route"], "total": 0, "active": 0, "applied": 0, "expired": 0},
        )
        route["total"] += 1
        route[item["status"].lower()] += 1
    route_summary = sorted(routes.values(), key=lambda route: (-route["total"], route["name"].casefold()))
    for route in route_summary:
        route["active_percent"] = round(route["active"] / route["total"] * 100)

    expiring = sorted(
        [item for item in all_passes if item["status"] == "Active" and item["days_remaining"] <= 30],
        key=lambda item: (item["days_remaining"], item["student_usn"].casefold()),
    )
    upcoming = []
    for item in all_passes:
        if item["status"] == "Active" and item["days_remaining"] <= 30:
            upcoming.append({**item, "notice_label": "Expires", "days_left": item["days_remaining"]})
        elif item["status"] == "Applied":
            days = (date.fromisoformat(item["valid_from"]) - today).days
            if 0 <= days <= 30:
                upcoming.append({**item, "notice_label": "Starts", "days_left": days})
    upcoming.sort(
        key=lambda item: (
            item["valid_until"] if item["notice_label"] == "Expires" else item["valid_from"],
            item["student_usn"].casefold(),
        )
    )

    events = [
        dict(row)
        for row in db.execute(
            "SELECT id, pass_id, student_usn, action, details, created_at FROM activity_events ORDER BY id DESC LIMIT 8"
        )
    ]
    for event in events:
        event["display_time"] = event["created_at"].replace("T", " ")[:16]
        event["when"] = event["created_at"]

    return {
        "passes": filtered_passes,
        "counts": counts,
        "pending_count": sum(
            item["status"] == "Applied" and not item["approved_at"] for item in all_passes
        ),
        "total": len(all_passes),
        "routes": route_summary,
        "route_labels": [item["name"] for item in route_summary],
        "route_counts": [route_counts[item["name"]] for item in route_summary],
        "popular_route": route_summary[0] if route_summary else None,
        "upcoming": upcoming,
        "expiring": expiring,
        "events": events,
        "query": query,
        "selected_status": selected_status,
        "date_from": date_from,
        "date_until": date_until,
        "statuses": STATUSES,
        "today": today.isoformat(),
        "weekday": today.strftime("%A").upper(),
        "default_until": (today + timedelta(days=365)).isoformat(),
        "default_start": today.isoformat(),
        "active_total": counts["Active"],
    }


def _safe_csv_cell(value: str) -> str:
    if value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def _font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    font_name = "arialbd.ttf" if bold else "arial.ttf"
    try:
        return ImageFont.truetype(font_name, size)
    except OSError:
        return ImageFont.load_default(size=size)


def _pass_png(pass_item: dict[str, Any], verify_url: str) -> io.BytesIO:
    image = Image.new("RGB", (1100, 680), "#0b1021")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 24, 1076, 656), radius=34, fill="#131c35", outline="#36456b", width=2)
    draw.rounded_rectangle((24, 24, 1076, 244), radius=34, fill="#17284b")
    draw.rectangle((24, 210, 1076, 246), fill="#17284b")
    draw.ellipse((774, -100, 1115, 245), fill="#233e64")
    draw.ellipse((885, -37, 1086, 164), fill="#244d67")
    draw.text((64, 54), "TRANSITVERSE  /  DIGITAL STUDENT PASS", font=_font(18, True), fill="#87eed7")
    draw.text((64, 106), "CAMPUS TRANSIT", font=_font(36, True), fill="#f3f6ff")
    draw.text((64, 167), f"PASS ID  {pass_item['public_id']}", font=_font(17), fill="#b9c9e6")
    draw.text((64, 289), "STUDENT", font=_font(14, True), fill="#8d9cba")
    draw.text((64, 318), pass_item["student_usn"], font=_font(27, True), fill="#f4f6fd")
    draw.text((64, 375), "ROUTE", font=_font(14, True), fill="#8d9cba")
    draw.text((64, 404), pass_item["route"][:38], font=_font(23, True), fill="#f4f6fd")
    draw.text((64, 463), "VALID FROM", font=_font(14, True), fill="#8d9cba")
    draw.text((64, 490), pass_item["valid_from"], font=_font(17), fill="#dbe4f7")
    draw.text((329, 463), "VALID UNTIL", font=_font(14, True), fill="#8d9cba")
    draw.text((329, 490), pass_item["valid_until"], font=_font(17), fill="#dbe4f7")
    status_color = {"Active": "#73e2c1", "Applied": "#f0c77b", "Expired": "#f18e9d"}[pass_item["status"]]
    draw.rounded_rectangle((64, 548, 220, 595), radius=20, fill="#223253")
    draw.ellipse((81, 565, 92, 576), fill=status_color)
    draw.text((103, 559), pass_item["status"].upper(), font=_font(16, True), fill=status_color)
    qr_image = qrcode.make(verify_url).convert("RGB").resize((205, 205))
    draw.rounded_rectangle((788, 309, 1019, 540), radius=15, fill="#f6f8fe")
    image.paste(qr_image, (801, 322))
    draw.text((804, 559), "SCAN TO VERIFY PASS", font=_font(13, True), fill="#bac7df")
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    output.seek(0)
    return output


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32),
        DATABASE=str(DATABASE_PATH),
        SEED_DEMO_DATA=True,
    )
    if test_config:
        app.config.update(test_config)
    app.config["DATABASE"] = str(app.config["DATABASE"])
    initialize_database(app.config["DATABASE"], app.config["SEED_DEMO_DATA"])

    @app.teardown_appcontext
    def close_db(_error: BaseException | None = None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.get("/")
    def index():
        query, selected_status, date_from, date_until = _read_filters()
        tab = request.args.get("tab", "overview").strip()
        if tab not in {"overview", "passes", "routes", "activity"}:
            tab = "overview"
        return render_template(
            "index.html",
            **dashboard_context(query, selected_status, date_from, date_until),
            tab=tab,
            editing=None,
        )

    @app.get("/passes/export.csv")
    def export_passes():
        query, selected_status, date_from, date_until = _read_filters()
        data = dashboard_context(query, selected_status, date_from, date_until)
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(("Pass ID", "Student USN", "Route", "Valid From", "Valid Until", "Status", "Approved"))
        for item in data["passes"]:
            writer.writerow(
                tuple(
                    _safe_csv_cell(str(value))
                    for value in (
                        item["public_id"],
                        item["student_usn"],
                        item["route"],
                        item["valid_from"],
                        item["valid_until"],
                        item["status"],
                        "Yes" if item["approved_at"] else "No",
                    )
                )
            )
        return current_app.response_class(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=transitverse-passes.csv"},
        )

    @app.post("/passes")
    def create_pass():
        pass_data, error = validate_pass(request.form)
        if error:
            flash(error, "error")
            return redirect(url_for("index", tab="passes"))
        db = get_db()
        now = utc_now()
        cursor = db.execute(
            """
            INSERT INTO bus_passes
                (public_id, student_usn, route, valid_from, valid_until, approved_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, NULL, ?, ?)
            """,
            (public_id(), *(pass_data[field] for field in PASS_FIELDS), now, now),
        )
        log_activity(db, cursor.lastrowid, pass_data["student_usn"], "Applied", f"Applied for {pass_data['route']}.")
        db.commit()
        flash("Application saved. It will become Active after approval and on its valid start date.", "success")
        return redirect(url_for("index", tab="passes"))

    @app.get("/passes/<int:pass_id>/edit")
    def edit_pass(pass_id: int):
        row = get_db().execute("SELECT * FROM bus_passes WHERE id = ?", (pass_id,)).fetchone()
        if row is None:
            abort(404)
        query, selected_status, date_from, date_until = _read_filters()
        return render_template(
            "index.html",
            **dashboard_context(query, selected_status, date_from, date_until),
            tab="passes",
            editing=dict(row),
        )

    @app.post("/passes/<int:pass_id>/edit")
    def update_pass(pass_id: int):
        db = get_db()
        existing = db.execute("SELECT * FROM bus_passes WHERE id = ?", (pass_id,)).fetchone()
        if existing is None:
            abort(404)
        pass_data, error = validate_pass(request.form, pass_id)
        if error:
            flash(error, "error")
            return redirect(url_for("edit_pass", pass_id=pass_id))
        db.execute(
            """
            UPDATE bus_passes
            SET student_usn = ?, route = ?, valid_from = ?, valid_until = ?, updated_at = ?
            WHERE id = ?
            """,
            (*(pass_data[field] for field in PASS_FIELDS), utc_now(), pass_id),
        )
        log_activity(db, pass_id, pass_data["student_usn"], "Edited", f"Updated pass {existing['public_id']}.")
        db.commit()
        flash("Bus pass updated successfully.", "success")
        return redirect(url_for("index", tab="passes"))

    @app.post("/passes/<int:pass_id>/approve")
    def approve_pass(pass_id: int):
        db = get_db()
        existing = db.execute("SELECT * FROM bus_passes WHERE id = ?", (pass_id,)).fetchone()
        if existing is None:
            abort(404)
        item = pass_with_status(existing)
        if item["status"] == "Expired":
            flash("An expired pass cannot be approved. Create a renewal instead.", "error")
            return redirect(url_for("index", tab="passes"))
        if existing["approved_at"]:
            flash("This pass has already been approved.", "info")
            return redirect(url_for("index", tab="passes"))
        pass_data, error = validate_pass(
            {field: existing[field] for field in PASS_FIELDS},
            pass_id,
        )
        if error:
            flash(error, "error")
            return redirect(url_for("index", tab="passes"))
        now = utc_now()
        db.execute(
            "UPDATE bus_passes SET approved_at = ?, updated_at = ? WHERE id = ?",
            (now, now, pass_id),
        )
        log_activity(db, pass_id, pass_data["student_usn"], "Approved", f"Approved pass {existing['public_id']}.")
        db.commit()
        flash("Pass approved. It is Active now or will activate on its start date.", "success")
        return redirect(url_for("index", tab="passes"))

    @app.post("/passes/<int:pass_id>/renew")
    def renew_pass(pass_id: int):
        db = get_db()
        existing = db.execute("SELECT * FROM bus_passes WHERE id = ?", (pass_id,)).fetchone()
        if existing is None:
            abort(404)
        pass_data, error = validate_pass(
            {
                "student_usn": existing["student_usn"],
                "route": existing["route"],
                "valid_from": request.form.get("valid_from", ""),
                "valid_until": request.form.get("valid_until", ""),
            }
        )
        if error:
            flash(error, "error")
            return redirect(url_for("index", tab="passes"))
        now = utc_now()
        cursor = db.execute(
            """
            INSERT INTO bus_passes
                (public_id, student_usn, route, valid_from, valid_until, approved_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, NULL, ?, ?)
            """,
            (public_id(), *(pass_data[field] for field in PASS_FIELDS), now, now),
        )
        log_activity(
            db,
            cursor.lastrowid,
            pass_data["student_usn"],
            "Renewal requested",
            f"Renewal created from {existing['public_id']} for {pass_data['valid_from']} to {pass_data['valid_until']}.",
        )
        db.commit()
        flash("Renewal application created and added as Applied.", "success")
        return redirect(url_for("index", tab="passes"))

    @app.post("/passes/<int:pass_id>/delete")
    def delete_pass(pass_id: int):
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT * FROM bus_passes WHERE id = ?", (pass_id,)).fetchone()
        if existing is None:
            db.rollback()
            abort(404)
        log_activity(
            db,
            pass_id,
            existing["student_usn"],
            "Deleted",
            f"Deleted pass {existing['public_id']} for {existing['route']}.",
        )
        db.execute("DELETE FROM bus_passes WHERE id = ?", (pass_id,))
        db.commit()
        flash("Bus pass deleted. Its history remains in the activity timeline.", "success")
        return redirect(url_for("index", tab="passes"))

    @app.get("/passes/<int:pass_id>/qr.svg")
    def pass_qr(pass_id: int):
        existing = get_db().execute("SELECT public_id FROM bus_passes WHERE id = ?", (pass_id,)).fetchone()
        if existing is None:
            abort(404)
        verify_url = request.url_root.rstrip("/") + url_for("verify_pass", pass_code=existing["public_id"])
        image = qrcode.make(verify_url, image_factory=SvgPathImage, box_size=6, border=2)
        output = io.BytesIO()
        image.save(output)
        return current_app.response_class(output.getvalue(), mimetype="image/svg+xml")

    @app.get("/passes/<int:pass_id>/download.png")
    def download_pass(pass_id: int):
        existing = get_db().execute("SELECT * FROM bus_passes WHERE id = ?", (pass_id,)).fetchone()
        if existing is None:
            abort(404)
        pass_item = pass_with_status(existing)
        verify_url = request.url_root.rstrip("/") + url_for("verify_pass", pass_code=pass_item["public_id"])
        return send_file(
            _pass_png(pass_item, verify_url),
            mimetype="image/png",
            as_attachment=True,
            download_name=f"{pass_item['public_id'].lower()}-bus-pass.png",
        )

    @app.get("/verify/<pass_code>")
    def verify_pass(pass_code: str):
        existing = get_db().execute("SELECT * FROM bus_passes WHERE public_id = ?", (pass_code.upper(),)).fetchone()
        if existing is None:
            return render_template("verify.html", pass_item=None), 404
        return render_template("verify.html", pass_item=pass_with_status(existing))

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=False)
