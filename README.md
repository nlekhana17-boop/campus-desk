# TransitVerse — Smart Campus Bus Pass Management

TransitVerse is a local Flask + SQLite student project with a futuristic mobility-control dashboard, Three.js procedural fleet and campus models, Chart.js analytics, digital pass QR verification, and a durable activity timeline.

## Features

- **Overview:** SQLite-backed total/active/pending/expired counts, popular route, pass-status doughnut chart, route-distribution chart, seven-day expiry warnings, upcoming start dates, and recent activity.
- **Pass registry:** Create, search by USN/route/pass ID, filter by status and validity dates, edit, approve, renew, delete, and export the filtered result to CSV.
- **3D fleet model:** Original bus assembled from Three.js geometry (body, windows, wheels, hubs, lights, shadowed display stand); drag to orbit and use arrow keys.
- **Route explorer:** Procedural miniature campus, labeled fictional stops, glowing roads, animated bus, route selector, and route analytics. Drag the map or use arrow keys.
- **Digital pass:** Animated flip card, unique pass ID, local QR verification, and downloadable PNG pass.
- **Live preview:** USN, route, dates, and calculated status update while editing the pass form.
- **Quality of life:** Dark/light theme preference, responsive navigation and layout, reduced-motion support, keyboard-operable 3D canvases, and CSS illustrations if WebGL/Three.js are unavailable.
- **Audit trail:** Creates, edits, approvals, renewal requests, and deletions remain visible in the activity log. Removing a pass does not erase its audit event.

## Business rules

- A new request is **Applied** and must be approved.
- An approved pass becomes **Active** when its start date arrives; an end date before today always makes it **Expired**.
- Pass validity windows for the same USN may not overlap. This protects the one-active-pass rule at both application and approval time.
- Dates must use valid `YYYY-MM-DD` values, and Valid Until must be on or after Valid From.
- Renewal creates a new Applied record and passes the same overlap and date validation.
- The existing `buspass.db` is migrated in place: legacy records are preserved and assigned unique TransitVerse IDs. A fresh database receives fictional exhibition demo records.

## Requirements and installation (Windows / VS Code)

Use Python 3.10+ and PowerShell from the project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

In VS Code, open this folder, select `.venv\Scripts\python.exe` with **Python: Select Interpreter**, then run `app.py` or use the integrated terminal commands above. Open `http://127.0.0.1:5000`.

The page uses Three.js and Chart.js from CDN script URLs. Application data stays in the local SQLite database. If the Three.js CDN/WebGL is not available, the built-in CSS bus and route-map illustrations remain visible; if Chart.js is unavailable, the text summaries still work.

## Demonstration checklist

1. Open **Overview** and review the pass totals, charts, route popularity, expiry watch, and activity.
2. Open **Pass registry** and try searching a USN or route, filtering by status, or filtering by validity dates.
3. Use **View digital pass**, flip to the QR side, and download the PNG. The QR opens a local verification page.
4. Approve an Applied request. A future-start pass stays Applied until the start date.
5. Try an overlapping pass for the same USN; it should be rejected with a clear message.
6. Renew an expiring or expired pass; the renewal is a separate Applied application.
7. Open **Route explorer**, change the selected route, and drag the miniature city.
8. Open **Activity log** to see the durable audit events.
9. Toggle the theme; the preference is remembered in the browser.

## Screenshots

Captured from the running application:

- `screenshots/dashboard.png` — Overview and SQLite-backed analytics.
- `screenshots/registry.png` — Searchable pass registry and live application preview.
- `screenshots/routes.png` — Interactive 3D campus route explorer.

## Tests

```powershell
python -m unittest discover -s tests -v
```

Tests use temporary databases and do not alter the exhibition database.

## Project structure

```text
app.py                  Flask routes, validation, analytics, QR, and pass image
database.py             SQLite schema, migration, demo seeding, and pass status
buspass.db              Local project data
requirements.txt        Flask, Pillow, and QR dependencies
templates/              Dashboard and QR verification HTML
static/css/             Responsive glass UI, 3D-inspired styling, and themes
static/js/              Three.js models, Chart.js charts, preview, and controls
static/images/          Local visual fallback assets
tests/                  CRUD, validation, analytics, workflow, and download tests
screenshots/            Current application screenshots
prompts_used.md         Assessment prompt history and implementation prompts
```

TransitVerse is a local assessment/demo app and is not configured for internet-facing production use. It does not include user accounts or authorization.
