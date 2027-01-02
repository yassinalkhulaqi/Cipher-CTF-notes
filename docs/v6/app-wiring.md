# v6 App Wiring: the Integration Gateway

The v6 feature packages each ship a typed API facade, but until now those
facades were only reachable from their own tests. The integration gateway
(`redscribe.v6.integration`) mounts every discovered facade behind one stable
route shape and one in-process method shape, without changing any existing
route.

## Architecture

```
HTTP / in-process caller
        |
        v
+----------------------+     +----------------------------+
| ui.web.server        |     | GatewayDispatcher          |
|  /api/v6/<slug>/...  |---->|  v6:<slug>:<route>         |
+----------------------+     +-------------+--------------+
                                           |
                                           v
                             +-----------------------------+
                             | V6Gateway                   |
                             |  registry.require(slug)     |
                             |  adapter_for(spec.adapter)  |
                             |  facade = spec.build(ctx)   |
                             +------+-----------+----------+
                                    |           |
                    +---------------+           +----------------+
                    v                                            v
          +-------------------+                        +-------------------+
          | FeatureRegistry   |                        | Adapters          |
          | slug -> FeatureSpec|                       | dotted/path/      |
          | factory (optional)|                        | dispatch/         |
          +---------+---------+                        | unsupported       |
                    |                                  +---------+---------+
                    v                                            |
          +-------------------+                                  v
          | discover_features |                        +-------------------+
          | redscribe.v6.*   |                        | v6 feature facade |
          +-------------------+                        +-------------------+
```

* **Registry** (`registry.py`) walks `redscribe.v6` subpackages, imports each
  `api` module, and records the facade class it defines. The slug is the
  package name in kebab case: `redscribe.v6.evidence_lab` becomes
  `evidence-lab`. Factories are optional; a feature without one is listed but
  reported as unavailable.
* **Adapters** (`adapters.py`) hide the three facade shapes: dotted routes
  (`handle(route, payload)`), path routes (`handle(method, path, payload)`),
  and request objects (`dispatch(request)`).
* **Gateway** (`gateway.py`) resolves the slug, builds or reuses the facade,
  invokes it, and normalizes the reply into an envelope with a monotonic
  request id and an ETag.
* **Dispatcher helpers** (`gateway.py`, `memory.py`) let app code install the
  gateway over an existing dispatcher, or run it entirely in memory.

## Transports

### HTTP

| Method | Path | Auth | Notes |
| --- | --- | --- | --- |
| GET | `/api/v6/<slug>/<route>` | session token (`X-RedScribe-Token` or `?token=`) | Query string is passed to the facade as `query`. |
| POST | `/api/v6/<slug>/<route>` | session token | `Content-Type: application/json`; body is passed to the facade. |

For POST, the JSON body may carry transport fields:

```json
{
  "method": "POST",
  "query": {"limit": "5"},
  "body": {"title": "note"},
  "request_id": "client-supplied-id"
}
```

If `body` is present it becomes the facade payload. Otherwise every key
except the transport keys (`method`, `query`, `body`, `request_id`, `slug`,
`route`, `path`) is used as the payload. The URL query string is merged into
`query` (the session token is stripped first). GET requests use `method=GET`
and an empty body.

Every response reuses the project envelope:

```json
{
  "data": {"themes": 3, "tokens": 75},
  "meta": {"request_id": "v6-000001", "version": "6.0", "etag": "W/\"...\"", "page": 1, "per_page": 50, "total": 0}
}
```

Errors use `{"error": {"code": "...", "message": "...", "details": {}}, "meta": {...}}`.
The HTTP layer forwards the envelope status, the `ETag` header, and
`X-Request-ID`.

### In-process

The existing app dispatcher is a callable `(method, body) -> payload`.
`install_v6_gateway(dispatcher)` returns a wrapper that intercepts only
`v6` / `v6:` methods:

```python
from redscribe.v6.integration import install_v6_gateway

app_dispatch = install_v6_gateway(api.handle)
envelope = app_dispatch("v6:theme:theme.health", {"method": "GET"})
```

`InMemoryDispatcher` provides the same behavior without a vault or server:

```python
from redscribe.v6.integration import InMemoryDispatcher

dispatcher = InMemoryDispatcher()
dispatcher("v6:evidence-lab:evidence.health", {})
dispatcher.register("ping", lambda body: {"pong": True})
```

`GatewayDispatcher` is a callable and also exposes `.handle(...)` so it fits
both conventions used by `ui.web.server` and `ui.web.api`.

## Feature and route table

`python3 -m redscribe.v6.integration --list` prints the live table. Route
counts below are from the current tree; each route is listed by the CLI.

| Slug | Facade | Adapter | Mounted | Routes |
| --- | --- | --- | --- | --- |
| `a11y` | `A11yApi` | dotted | yes | 20 |
| `activity` | `ActivityApi` | dotted | yes | 18 |
| `analytics` | `AnalyticsApi` | dotted | yes | 26 |
| `automation-cli` | `AutomationApi` | dotted | yes | 23 |
| `capture-inbox` | `CaptureInboxApi` | dotted | yes | 20 |
| `commands` | `CommandCenterApi` | dotted | yes | 20 |
| `editor` | `EditorApi` | dotted | yes | 14 |
| `engagement` | `EngagementApi` | dispatch | yes | 12 |
| `evidence-lab` | `EvidenceApi` | dotted | yes | 16 |
| `findings` | `FindingApi` | path | yes | 14 |
| `foundation` | `FoundationApi` | dotted | yes | 17 |
| `graph-intel` | `GraphApi` | dotted | yes | 17 |
| `harness` | `HarnessApi` | dotted | yes | 20 |
| `integrations` | `IntegrationsApi` | dotted | yes | 15 |
| `playbooks` | `PlaybookApi` | dotted | yes | 18 |
| `portability` | `PortabilityApi` | dotted | yes | 14 |
| `query-lang` | `QueryApi` | dotted | yes | 16 |
| `release` | `ReleaseApi` | dotted | yes | 27 |
| `report-studio` | `ReportApi` | dotted | yes | 26 |
| `search` | `SearchApi` | dotted | yes | 13 |
| `security` | `SecurityApi` | dotted | yes | 19 |
| `sync` | `SyncApi` | dotted | yes | 20 |
| `theme` | `ThemeApi` | dotted | yes | 20 |
| `vault` | `VaultApi` | unsupported | no | 0 |

Representative routes:

| Request | Result |
| --- | --- |
| `GET /api/v6/theme/theme.health` | Theme counts and contrast status |
| `GET /api/v6/evidence-lab/evidence.health` | Evidence service health |
| `GET /api/v6/search/search.health` | Search journal/index health |
| `GET /api/v6/engagement/engagements` | List engagements |
| `POST /api/v6/engagement/engagements` | Create an engagement |
| `GET /api/v6/findings/findings` | List findings |
| `GET /api/v6/findings/findings/{id}` | Read one finding |
| `POST /api/v6/foundation/entity.create` | Create a foundation entity |

For path-style facades the route keeps its slashes:
`/api/v6/findings/findings/abc123`. For request-object facades the route may be
either the HTTP path (`/engagements/get`) or the route name
(`get_engagement`).

## Error mapping

| Source | Status | Code |
| --- | --- | --- |
| Unknown slug | 404 | `unknown_feature` |
| Unknown/empty route | 404 | `unknown_route` |
| Facade validation failure | 422 | facade code (e.g. `validation_failed`) |
| Facade `invalid_*` reply with 400 | 422 | preserved code |
| Conflict / duplicate / transition | 409 | `conflict` (or facade code) |
| Capability / auth denial | 403 | `capability_denied` (or facade code) |
| Missing resource (`KeyError`) | 404 | `unknown_route` |
| Feature without factory/adapter | 503 | `feature_unavailable` |
| Unexpected exception | 500 | `gateway_error`, message redacted |

Unexpected exceptions never leak their text: the envelope says
`Internal gateway error`, and the traceback goes to the server log.

## Envelope rules

1. A request id is always present. The gateway generates `v6-000001`,
   `v6-000002`, ...; a client-supplied id is honored and advances the counter.
2. `meta.request_id` is always the gateway id. If the facade produced its own
   id, it is kept as `meta.facade_request_id`.
3. `meta.etag` is the facade's ETag when present, otherwise a weak SHA-256 tag
   over the payload. Identical payloads produce identical ETags.
4. Facade bodies that are neither `data` nor `error` envelopes are wrapped as
   `{"data": <body>}`.

## Adding a feature factory

Factories live in `DEFAULT_FACTORIES` in
`src/redscribe/v6/integration/registry.py`. A factory receives a
`GatewayContext` (request, optional data directory, role) and returns a facade:

```python
def _widget_factory(context: GatewayContext) -> object:
    from redscribe.v6.widget.api import WidgetApi
    from redscribe.v6.widget.service import create_service

    return WidgetApi(create_service(role=context.role))


DEFAULT_FACTORIES = {
    # ...
    "widget": _widget_factory,
}
```

Discovery is automatic: adding `src/redscribe/v6/widget/api.py` with a
`WidgetApi` class is enough for the slug `widget` to appear. Until a factory is
registered, requests for it return `503 feature_unavailable`.

To support a new facade shape, add an adapter in `adapters.py` implementing
`routes(spec, facade)` and `dispatch(facade, request)`, then map its kind in
`adapter_for`.

## CLI

```bash
python3 -m redscribe.v6.integration --list
python3 -m redscribe.v6.integration --list --json --feature theme
python3 -m redscribe.v6.integration --route theme theme.health --method GET
python3 -m redscribe.v6.integration --route foundation entity.create \
    --method POST --body '{"title": "demo"}'
```

`--route` prints the envelope and exits non-zero when the reply is an error.
`--data-dir` and `--role` are forwarded to factories through
`GatewayContext`.

## Tests

`tests/v6_integration/` covers discovery, slug mapping, routing, error
mapping, unavailable features, request-id monotonicity, ETag stability, the
in-memory dispatcher, the real app dispatcher, the HTTP transport, and the
CLI.
