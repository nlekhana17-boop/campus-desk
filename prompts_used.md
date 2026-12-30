# AI-assisted development prompts

1. “Build a Bus Pass Management System” with SQLite persistence. Support adding a pass with Student USN, route, Valid From, and Valid Until; list all records; edit and delete; search and filter by key fields and status; show Applied, Active, and Expired counts; enforce one active pass per student; validate mandatory fields and invalid values with clear errors. Deliver the working application, SQLite database, source code, prompts, screenshots, and README.
2. “Refresh the theme to look more attractive with a dimensional 3D effect and distinct navigation tabs. Add features related to the bus-pass problem statement.”
3. “Act as an expert full-stack developer and 3D web designer. Build a complete Bus Pass Management System called TransitVerse directly in my VS Code workspace.”
4. Implement a Flask/SQLite pass registry with approval, date-based statuses, one-pass overlap checks, renewals, activity history, unique pass IDs, local QR verification, CSV export, and a downloadable digital pass.
5. Create the premium dark-navy, cyan, and purple responsive dashboard with Three.js procedural bus and campus models, Chart.js analytics, keyboard navigation, reduced-motion support, a CSS/WebGL fallback, and a live digital-pass form preview.
6. Add focused automated tests for pass CRUD, approval, validation, duplicate windows, renewals, analytics, CSV, QR verification, and download output.

Effective status is calculated from the validity dates and stored approval timestamp, so an approved pass can become Active on its start date and becomes Expired automatically after its final day.
