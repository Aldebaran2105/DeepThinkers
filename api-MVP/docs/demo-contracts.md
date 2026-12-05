# Demo API contracts

The demo router is registered from `app.modules.demo.router` under `/api/v1/demo` (with the configured API prefix).

Every route requires the normal bearer JWT and additionally returns 404 unless `DEMO_MODE` is set to a truthy value (`1`, `true`, `yes`, or `on`). `GET /demo/status` reports whether demo mode is enabled. `GET /demo/assets` returns only the hard-coded approved asset list. That list is deliberately empty until individual assets are reviewed and approved; the API never enumerates arbitrary filesystem paths or serves camera data.

No live or recorded camera snapshots are exposed. Do not add snapshot access, private/customer information, or unreviewed files to this package. Demo output is explicitly marked `source: demo` and must not be represented as a real operational measurement.
