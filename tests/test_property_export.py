from property_export import ExportRequest, InfraiClient, MaintenanceRequest, TenantDocument, InspectionReminder, export_property, render_csv


def test_export_contains_all_property_record_types_and_returns_link():
    calls = []

    def transport(method, path, body, headers):
        calls.append((method, path, body))
        if path.startswith("/v1/storage/object/presign/"):
            return 200, {"ok": True, "data": {"url": "https://download.example/p-9.csv"}}
        if path == "/v1/pdf/generate":
            return 200, {"ok": True, "data": {"id": "pdf-9"}}
        return 200, {"ok": True, "data": {}}

    request = ExportRequest(
        "p-9",
        (MaintenanceRequest("p-9", "4B", "Window latch", "open"),),
        (TenantDocument("p-9", "Nia", "lease", "2027-01-01"),),
        (InspectionReminder("p-9", "2026-12-01", "Lee"),),
    )
    result = export_property(request, InfraiClient("test-key", transport))
    assert result["download_url"] == "https://download.example/p-9.csv"
    csv_text = render_csv(request)
    assert all(kind in csv_text for kind in ("maintenance", "tenant_document", "inspection_reminder"))
    assert [call[0] for call in calls] == ["POST", "PUT", "POST", "POST"]
