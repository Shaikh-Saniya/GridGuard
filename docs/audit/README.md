# Grid-Guard-AI Audit Directory

This folder contains the machine-readable and supporting artifacts for the repository audit.

**Start with [`../PROJECT_AUDIT.md`](../PROJECT_AUDIT.md)** for the complete human- and agent-readable handoff document.

## Supporting Files
- `01_tree.txt` — Full directory tree (depth <= 5) with file sizes in bytes.
- `02_file_counts.json` — File counts by extension.
- `03_file_inventory.json` — File-level inventory of `backend/` and `frontend/src/` (215 files).
- `03_routes.json` — All 72 FastAPI routes with method, full path, handler, file, line, and subsystem.
- `03_models.json` — All 27 SQLAlchemy ORM models with table name, columns, file, and line.
- `12_dependencies.md` — Python and npm dependencies mapped to importing subsystems.
- `13_data_inventory.json` — Inventory of CSVs (241), model artefacts (132), and YAML configs (7).
