"""Property-management export workflow backed by Infrai storage and PDF APIs."""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class InfraiError(RuntimeError):
    def __init__(self, error: Mapping[str, Any], status: int):
        self.error = error
        self.status = status
        super().__init__(str(error.get("message", error.get("code", "Infrai request failed"))))


@dataclass(frozen=True)
class MaintenanceRequest:
    property_id: str
    unit: str
    description: str
    status: str


@dataclass(frozen=True)
class TenantDocument:
    property_id: str
    tenant_name: str
    document_type: str
    expires_on: str


@dataclass(frozen=True)
class InspectionReminder:
    property_id: str
    due_on: str
    inspector: str


@dataclass(frozen=True)
class ExportRequest:
    property_id: str
    maintenance: tuple[MaintenanceRequest, ...] = ()
    documents: tuple[TenantDocument, ...] = ()
    inspections: tuple[InspectionReminder, ...] = ()


Transport = Callable[[str, str, Mapping[str, Any] | None, Mapping[str, str]], tuple[int, Mapping[str, Any]]]


class InfraiClient:
    def __init__(self, api_key: str | None = None, transport: Transport | None = None):
        self.api_key = api_key or os.environ.get("INFRAI_API_KEY")
        if not self.api_key:
            raise ValueError("INFRAI_API_KEY is required")
        self.transport = transport or self._request

    def _request(self, method: str, path: str, body: Mapping[str, Any] | None, headers: Mapping[str, str]) -> tuple[int, Mapping[str, Any]]:
        request_headers = {"Authorization": "Bearer " + self.api_key, "Content-Type": "application/json", **headers}
        request = Request("https://api.infrai.cc" + path, method=method, headers=request_headers)
        payload = None if body is None else json.dumps(body).encode("utf-8")
        for attempt in range(4):
            try:
                with urlopen(request, data=payload, timeout=30) as response:
                    return response.status, json.loads(response.read().decode("utf-8"))
            except HTTPError as exc:
                if exc.code == 429 and attempt < 3:
                    retry_after = exc.headers.get("Retry-After")
                    time.sleep(float(retry_after) if retry_after else 2**attempt)
                    continue
                try:
                    return exc.code, json.loads(exc.read().decode("utf-8"))
                except json.JSONDecodeError:
                    raise
            except URLError:
                if attempt == 3:
                    raise
                time.sleep(2**attempt)
        raise RuntimeError("request retry limit reached")

    def call(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        status, envelope = self.transport(method, path, body, {})
        if not envelope.get("ok"):
            raise InfraiError(envelope.get("error", {}), status)
        return envelope.get("data", {})

    def ensure_bucket(self, bucket: str) -> Mapping[str, Any]:
        return self.call("POST", "/v1/storage/bucket/create", {"name": bucket})

    def presign_download(self, bucket: str, key: str) -> str:
        # storage.object.presign is the download-link capability used here.
        data = self.call("POST", f"/v1/storage/object/presign/{bucket}/{key}", {"op": "get", "expires_seconds": 900})
        return str(data["url"])

    def generate_pdf(self, markdown: str) -> Mapping[str, Any]:
        return self.call("POST", "/v1/pdf/generate", {"markdown": markdown, "page_size": "A4", "orientation": "portrait", "store": True})


def _rows(request: ExportRequest) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    rows.extend({"property_id": r.property_id, "record_type": "maintenance", "subject": r.unit, "detail": r.description, "date_or_status": r.status} for r in request.maintenance)
    rows.extend({"property_id": d.property_id, "record_type": "tenant_document", "subject": d.tenant_name, "detail": d.document_type, "date_or_status": d.expires_on} for d in request.documents)
    rows.extend({"property_id": i.property_id, "record_type": "inspection_reminder", "subject": i.inspector, "detail": "inspection", "date_or_status": i.due_on} for i in request.inspections)
    return rows


def render_csv(request: ExportRequest) -> str:
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["property_id", "record_type", "subject", "detail", "date_or_status"])
    writer.writeheader()
    writer.writerows(_rows(request))
    return output.getvalue()


def export_property(request: ExportRequest, client: InfraiClient, bucket: str = "property-exports") -> dict[str, str]:
    """Create one CSV export and a matching PDF summary, returning the CSV download link."""
    if not request.property_id:
        raise ValueError("property_id is required")
    client.ensure_bucket(bucket)
    csv_text = render_csv(request)
    key = f"exports/{request.property_id}.csv"
    encoded = base64.b64encode(csv_text.encode("utf-8")).decode("ascii")
    client.call("PUT", f"/v1/storage/object/put/{bucket}/{key}", {"data_base64": encoded, "content_type": "text/csv"})
    markdown = f"# Property export\n\nProperty: {request.property_id}\n\nRecords: {len(_rows(request))}"
    pdf = client.generate_pdf(markdown)
    return {"download_url": client.presign_download(bucket, key), "pdf_id": str(pdf.get("id", pdf.get("key", ""))), "object_key": key}


def main() -> None:
    request = ExportRequest(
        property_id="building-17",
        maintenance=(MaintenanceRequest("building-17", "2A", "Leaking tap", "open"),),
        documents=(TenantDocument("building-17", "Ava Chen", "lease", "2027-04-30"),),
        inspections=(InspectionReminder("building-17", "2026-10-15", "M. Rivera"),),
    )
    result = export_property(request, InfraiClient())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
