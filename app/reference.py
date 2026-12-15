"""Illustrative reference data: a transaction ledger and a cross-system identity directory.

In a real deployment these would be read-only adapters over the payment processor, billing,
ticketing and comms systems. Here they are JSON files in samples/reference/ (synthetic data).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from app.normalize import normalize_phone

DEFAULT_DIR = Path(__file__).resolve().parent.parent / "samples" / "reference"


@dataclass
class ReferenceData:
    transactions: dict[str, dict] = field(default_factory=dict)
    customers: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, directory: str | Path | None = None) -> ReferenceData:
        directory = Path(directory or os.environ.get("REFERENCE_DATA_DIR") or DEFAULT_DIR)
        ledger_path = directory / "ledger.json"
        directory_path = directory / "identity_directory.json"
        transactions: dict[str, dict] = {}
        customers: list[dict] = []
        if ledger_path.is_file():
            for txn in json.loads(ledger_path.read_text(encoding="utf-8"))["transactions"]:
                transactions[txn["transaction_id"]] = txn
        if directory_path.is_file():
            customers = json.loads(directory_path.read_text(encoding="utf-8"))["customers"]
        return cls(transactions=transactions, customers=customers)

    def find_by_customer_id(self, customer_id: str) -> list[tuple[str, str]]:
        return [
            (c["customer_id"], "customer ID in billing")
            for c in self.customers
            if c["customer_id"].lower() == customer_id.strip().lower()
        ]

    def find_by_email(self, email: str) -> list[tuple[str, str]]:
        email = email.strip().lower()
        hits = []
        for c in self.customers:
            s = c["systems"]
            if s.get("billing_email", "").lower() == email:
                hits.append((c["customer_id"], "billing email"))
            elif email in [e.lower() for e in s.get("ticketing_emails", [])]:
                hits.append((c["customer_id"], "alternate email from ticketing system"))
        return hits

    def find_by_phone(self, phone: str) -> list[tuple[str, str]]:
        target = normalize_phone(phone)
        if len(target) < 7:
            return []
        return [
            (c["customer_id"], "phone from comms system")
            for c in self.customers
            if target in [normalize_phone(p) for p in c["systems"].get("comms_phones", [])]
        ]

    def cards_for(self, customer_id: str) -> list[str]:
        for c in self.customers:
            if c["customer_id"] == customer_id:
                return c["systems"].get("card_last4s", [])
        return []
