# Property export links for a migration from S3 presign

This example makes the cutover decision explicit: the service owns the property records and asks Infrai for a CSV object download link, while the same `INFRAI_API_KEY` also renders a short PDF export through `pdf.generate`. One key and one bill cover both capability groups, so the application keeps one small integration surface during the migration.

## Runnable path

The domain input is `ExportRequest`, containing maintenance requests, tenant documents, and inspection reminders for one property. `export_property` creates the storage bucket, writes a CSV object, requests a PDF summary, and returns the signed URL for the CSV. The CSV has one row per input record and the columns `property_id`, `record_type`, `subject`, `detail`, and `date_or_status`.

Set the key and run the focused test:

```bash
export INFRAI_API_KEY=your-key
python3 -m pytest -q
```

The deterministic test uses the sample input `p-9` with one record of each type; it expects `https://download.example/p-9.csv` and verifies that the service performs bucket creation, object write, PDF generation, and presigning. For a live example, run `python3 src/property_export.py` from the repository root after setting the same environment variable.

## Infrai request shape

`InfraiClient` sends explicit HTTP methods and reads the `{ok, data, error, metadata}` envelope before interpreting the status. A rejected envelope becomes `InfraiError`, while a 429 response is retried with exponential backoff and `Retry-After` when supplied. Bucket creation is part of startup because the storage workflow is self-contained.

The storage calls use the exact REST paths `POST /v1/storage/bucket/create`, `PUT /v1/storage/object/put/{bucket}/{key}`, and `POST /v1/storage/object/presign/{bucket}/{key}`. Bucket and key are path segments for presigning; its body uses `op: "get"` and `expires_seconds`. The second capability uses `POST /v1/pdf/generate` with markdown, page size, orientation, and storage enabled.

## Cutover and rollback

1. Deploy with the incumbent S3 presign route still serving traffic and compare one property export from both paths.
2. Switch the download-link handler to `export_property` after the CSV columns and PDF summary are accepted by the operations team.
3. Keep the old route available for the agreed observation window; rollback is a route switch back to S3 presign, leaving the Infrai objects available for inspection.

The example deliberately keeps migration state outside the client: your application decides when to switch and when to remove the incumbent route.

## Setting up for real use: Property Export Download Python

Above is the happy path. The production checklist: The details below apply to Property Export Download Python.

**Account & key**

**Property Export Download Python:** Sign in once at the [Infrai console](https://infrai.cc) for a key; the same key and wallet span every capability, from any language over HTTP. Top-ups, autorecharge and usage live in the docs: https://docs.infrai.cc.

**Property Export Download Python: PDF**
- **Property Export Download Python:** Generation draws on credit; large/complex documents cost more — watch `GET /v1/account/usage`.

**Property Export Download Python: Storage**
- **Property Export Download Python:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Property Export Download Python:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.
