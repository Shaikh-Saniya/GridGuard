# Replay Subsystem Copy Instructions

1. Copy `replay_export/backend/` files to `<target>/backend/`.
2. Copy `replay_export/frontend/` files to `<target>/frontend/`.
3. Copy `replay_export/tests/` and `replay_export/reports/` to `<target>/`.
4. Merge or copy `replay_export/_shared/` files into `<target>/` as needed.
5. Register `routes_replay.router` (transformer) and `motor_router` (motor) in `<target>/backend/app/main.py`.
6. Run `pytest tests/test_replay_and_api.py tests/motor/test_motor_simulation_replay.py`.
