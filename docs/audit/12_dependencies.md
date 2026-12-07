# Dependencies Audit

## Python Packages
| File | Spec | Subsystems Importing |
|---|---|---|
| `backend/requirements.txt` | `fastapi>=0.110.0` | iot, motor, other, shared, transformer |
| `backend/requirements.txt` | `uvicorn[standard]>=0.28.0` | none detected |
| `backend/requirements.txt` | `sqlalchemy>=2.0.28` | iot, motor, other, shared, transformer |
| `backend/requirements.txt` | `alembic>=1.13.1` | other |
| `backend/requirements.txt` | `pydantic>=2.6.4` | iot, motor, other, shared, transformer |
| `backend/requirements.txt` | `pydantic-settings>=2.2.1` | none detected |
| `backend/requirements.txt` | `email-validator>=2.0.0` | none detected |
| `backend/requirements.txt` | `pyjwt>=2.8.0` | none detected |
| `backend/requirements.txt` | `httpx>=0.27.0` | other |
| `backend/requirements.txt` | `python-multipart>=0.0.9` | none detected |
| `backend/requirements.txt` | `reportlab>=4.1.0` | other |
| `backend/requirements.txt` | `websockets>=12.0` | none detected |
| `backend/requirements.txt` | `psycopg[binary]` | none detected |
| `backend/requirements.txt` | `pyyaml>=6.0` | none detected |
| `backend/requirements.txt` | `numpy>=1.26,<2` | other |
| `backend/requirements.txt` | `pandas>=2.0` | none detected |
| `backend/requirements.txt` | `joblib>=1.3` | none detected |
| `backend/requirements.txt` | `scikit-learn>=1.4` | none detected |
| `backend/requirements.txt` | `tensorflow-cpu>=2.16,<2.19` | none detected |
| `backend/requirements-dev.txt` | `-r requirements.txt` | none detected |
| `backend/requirements-dev.txt` | `pytest>=8.0` | transformer |
| `backend/requirements-dev.txt` | `pytest-cov>=5.0` | none detected |
| `backend/requirements-dev.txt` | `ruff>=0.6` | none detected |

## npm Packages
| Section | Package | Version | Subsystems Importing |
|---|---|---|---|
| dependencies | `@tailwindcss/vite` | `^4.3.3` | none detected |
| dependencies | `lucide-react` | `^1.48.0` | frontend |
| dependencies | `react` | `^19.2.8` | frontend |
| dependencies | `react-dom` | `^19.2.8` | frontend |
| dependencies | `react-router-dom` | `^7.18.4` | frontend |
| dependencies | `recharts` | `^3.10.1` | frontend |
| dependencies | `tailwindcss` | `^4.3.3` | none detected |
| dependencies | `three` | `^0.187.0` | frontend |
| devDependencies | `@types/react` | `^19.2.18` | none detected |
| devDependencies | `@types/react-dom` | `^19.2.7` | none detected |
| devDependencies | `@vitejs/plugin-react` | `^6.1.1` | none detected |
| devDependencies | `oxlint` | `^1.81.0` | none detected |
| devDependencies | `vite` | `^8.3.0` | none detected |