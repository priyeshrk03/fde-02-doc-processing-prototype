from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.mock import MockExtractor
from app.reference import ReferenceData

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
TODAY = date(2026, 12, 15)  # fixed "today" so deadline checks are deterministic


@pytest.fixture
def reference() -> ReferenceData:
    return ReferenceData.load(SAMPLES / "reference")


@pytest.fixture
def client(reference) -> TestClient:
    app = create_app(provider=MockExtractor(), reference=reference, today=lambda: TODAY)
    return TestClient(app)


def upload(client: TestClient, name: str):
    path = SAMPLES / name
    return client.post("/api/documents", files={"file": (name, path.read_bytes())})
