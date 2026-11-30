"""Validation helpers for OpenClaw browser-assisted supplier capture."""

from __future__ import annotations

import re
from typing import Literal
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


_HAZARD_CODE_RE = re.compile(r"^H\d{3}[A-Z]?$")


class SupplierOffer(BaseModel):
    """A package-size / price pairing extracted from a product page."""

    package_size: str = Field(min_length=1)
    price: str = Field(min_length=1)
    currency: str | None = None
    availability: str | None = None


class OpenClawSupplierCapture(BaseModel):
    """Validated output schema for browser-assisted supplier capture."""

    query_name: str = Field(min_length=1)
    supplier: str = Field(min_length=1)
    capture_status: Literal["success", "not_found", "blocked", "unreachable", "error"] = "success"
    product_title: str | None = None
    product_code: str | None = None
    cas_number: str | None = None
    purity: str | None = None
    grade: str | None = None
    package_sizes: list[str] = Field(default_factory=list)
    offers: list[SupplierOffer] = Field(default_factory=list)
    unit_price: str | None = None
    currency: str | None = None
    product_url: str | None = None
    sds_url: str | None = None
    ghs_hazard_codes: list[str] = Field(default_factory=list)
    signal_word: str | None = None
    storage_temp: str | None = None
    commercially_available: bool | None = None
    needs_review: bool = False
    capture_confidence: float | None = None
    evidence_text: str = Field(min_length=1)
    evidence_url: str = Field(min_length=1)
    captured_at: str | None = None

    @field_validator("query_name", "supplier", "product_title", "product_code", "cas_number", "purity", "grade", "unit_price", "currency", "product_url", "sds_url", "signal_word", "storage_temp", "evidence_text", "evidence_url", "captured_at", mode="before")
    @classmethod
    def _strip_text(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("package_sizes", mode="before")
    @classmethod
    def _normalize_package_sizes(cls, value: Any) -> list[str]:
        if value in (None, "", [], {}):
            return []
        if isinstance(value, str):
            value = re.split(r"[|;,]\s*", value)
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise TypeError("package_sizes must be a string or list")

    @field_validator("ghs_hazard_codes", mode="before")
    @classmethod
    def _normalize_hazard_codes(cls, value: Any) -> list[str]:
        if value in (None, "", [], {}):
            return []
        if isinstance(value, str):
            value = re.split(r"[|,;\s]+", value)
        if not isinstance(value, list):
            raise TypeError("ghs_hazard_codes must be a string or list")
        normalized: list[str] = []
        for item in value:
            code = str(item).strip().upper()
            if not code:
                continue
            if _HAZARD_CODE_RE.match(code):
                normalized.append(code)
        return list(dict.fromkeys(normalized))

    @field_validator("capture_confidence")
    @classmethod
    def _validate_confidence(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not 0.0 <= value <= 1.0:
            raise ValueError("capture_confidence must be between 0.0 and 1.0")
        return value

    @model_validator(mode="after")
    def _validate_and_fill(self) -> "OpenClawSupplierCapture":
        if self.capture_status == "success":
            if not any([self.product_title, self.product_code, self.cas_number]):
                raise ValueError("Successful captures require at least one of product_title, product_code, or cas_number.")
            if not self.product_url:
                raise ValueError("Successful captures require product_url.")
        else:
            self.needs_review = True

        if not self.package_sizes and self.offers:
            self.package_sizes = [offer.package_size for offer in self.offers]
        if not self.unit_price and self.offers:
            self.unit_price = self.offers[0].price
        if not self.currency and self.offers and self.offers[0].currency:
            self.currency = self.offers[0].currency
        if self.commercially_available is None:
            self.commercially_available = True
        return self

    def to_import_record(self, *, min_confidence: float = 0.75) -> dict[str, Any]:
        """Convert the validated capture into a supplier record import dict."""
        needs_review = self.needs_review or self.capture_status != "success"
        if self.capture_confidence is not None and self.capture_confidence < min_confidence:
            needs_review = True
        if self.capture_status == "success" and (not self.product_code or not self.cas_number):
            needs_review = True

        offers = [
            {
                "package_size": offer.package_size,
                "price": offer.price,
                **({"currency": offer.currency} if offer.currency else {}),
                **({"availability": offer.availability} if offer.availability else {}),
            }
            for offer in self.offers
        ]
        return {
            "name": self.product_title or self.query_name,
            "query_name": self.query_name,
            "supplier": self.supplier,
            "capture_status": self.capture_status,
            "product_title": self.product_title,
            "product_code": self.product_code,
            "cas_number": self.cas_number,
            "purity": self.purity,
            "grade": self.grade,
            "package_sizes": self.package_sizes,
            "offers": offers,
            "unit_price": self.unit_price,
            "currency": self.currency,
            "product_url": self.product_url,
            "sds_url": self.sds_url,
            "ghs_hazard_codes": self.ghs_hazard_codes,
            "signal_word": self.signal_word,
            "storage_temp": self.storage_temp,
            "commercially_available": self.commercially_available,
            "needs_review": needs_review,
            "capture_confidence": self.capture_confidence,
            "evidence_text": self.evidence_text,
            "evidence_url": self.evidence_url,
            "captured_at": self.captured_at,
            "source_capture_method": "openclaw",
        }


def validate_capture_records(records: list[dict[str, Any]], *, min_confidence: float = 0.75) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate a list of raw capture dicts, returning normalized records and errors."""
    normalized: list[dict[str, Any]] = []
    errors: list[str] = []
    for index, record in enumerate(records, start=1):
        try:
            capture = OpenClawSupplierCapture.model_validate(record)
            normalized.append(capture.to_import_record(min_confidence=min_confidence))
        except Exception as exc:
            errors.append(f"record {index}: {exc}")
    return normalized, errors
