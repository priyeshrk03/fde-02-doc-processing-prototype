"""In-memory document store (prototype only: data is lost on restart)."""

from __future__ import annotations

import threading
import uuid

from app.schemas import DocumentRecord


class DocumentStore:
    def __init__(self) -> None:
        self._docs: dict[str, DocumentRecord] = {}
        self._lock = threading.Lock()

    def new_id(self) -> str:
        return uuid.uuid4().hex[:12]

    def save(self, record: DocumentRecord) -> DocumentRecord:
        with self._lock:
            self._docs[record.id] = record
        return record

    def get(self, doc_id: str) -> DocumentRecord | None:
        with self._lock:
            return self._docs.get(doc_id)

    def all(self) -> list[DocumentRecord]:
        with self._lock:
            return list(self._docs.values())
