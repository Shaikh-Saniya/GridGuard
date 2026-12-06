# Motor Subsystem Copy Instructions

1. Copy `motor_export/backend/app/motor/` to `<target>/backend/app/motor/`.
2. Copy `motor_export/tests/motor/` and `motor_export/tests/iot/` to `<target>/tests/`.
3. Copy `motor_export/frontend/src/` files (`types/motor.ts`, `services/motorApi.ts`, `context/MotorContext.tsx`, `components/motor/*`, `modules/motor/*`) to `<target>/frontend/src/`.
4. For each file in `motor_export/_shared/`:
   - If `<target>/backend/app/config.py` already exists, merge `DATABASE_URL` manually (or update `backend/app/motor/database.py` to import `DATABASE_URL` from your target config).
   - Otherwise, copy `_shared/backend/app/config.py` to `<target>/backend/app/config.py`.
5. Add to `<target>/backend/app/main.py`:
   ```python
   from app.motor.database import ensure_motor_schema
   from app.motor.routes import motor_router
   from app.motor.ws import router as motor_ws_router
   ```
   In startup/lifespan:
   ```python
   ensure_motor_schema()
   ```
   After app creation:
   ```python
   app.include_router(motor_router, prefix="/api/v1")
   app.include_router(motor_ws_router)
   ```
6. Install Python dependencies:
   ```bash
   pip install "fastapi>=0.115.0" "sqlalchemy>=2.0.0" "pydantic>=2.7.0" "pyyaml>=6.0" "websockets>=13.0" "httpx>=0.27.0" "pytest>=8.0.0" "python-multipart>=0.0.9"
   ```
7. Run tests:
   ```bash
   pytest tests/motor tests/iot
   ```
8. Verify `GET /api/v1/motor/overview` returns `200`.
