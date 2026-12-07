# Motor backend wiring

- The motor router was already composed in `backend/app/api/v1/router.py`.
- Added `/motor/overview` and `/motor/devices` read routes.
- Added motor device and protective-trip models and an Alembic migration.
- CORS already includes `http://localhost:5173`.
- `pyyaml>=6.0` was already present in `backend/requirements.txt`.
