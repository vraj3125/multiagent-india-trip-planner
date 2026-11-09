"""Write the FastAPI OpenAPI schema to frontend/openapi.json (input for openapi-typescript)."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("LLM_MODE", "fake")

from app.api.main import create_app  # noqa: E402
from app.config import Settings  # noqa: E402

out = Path(__file__).resolve().parents[1] / "frontend" / "openapi.json"
out.write_text(json.dumps(create_app(Settings(_env_file=None)).openapi(), indent=1), encoding="utf-8")
print(f"wrote {out}")
