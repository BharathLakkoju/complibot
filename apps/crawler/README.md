# CompliBot crawler

HTTP service that collects privacy, terms, and cookie pages from a seed URL.

## Run

From `apps/crawler`:

```bash
go run ./cmd/crawler
```

The server listens on `:8081`. Pass `-addr` to change it.

## Endpoints

`GET /health` returns `{"ok":true}`.

`POST /v1/crawl` accepts:

```json
{
  "seedUrl": "https://example.com",
  "kinds": ["privacy", "terms", "cookie"],
  "limits": { "maxPages": 30, "maxBytesPerPage": 1500000, "timeoutSec": 45 }
}
```

The response lists fetched pages and any requested kinds that were not found:

```json
{
  "pages": [{ "url": "", "kind": "", "title": "", "text": "", "statusCode": 200 }],
  "missingKinds": ["cookie"]
}
```

The crawler prefers `https`, stays on the seed host (including its `www` variant), reads `robots.txt`, and refuses private, link-local, and loopback addresses. Loopback is allowed only when the seed host is `localhost`, so local fixture sites can be scanned.

## Tests

From `apps/crawler`:

```bash
go test ./...
```
