# Bastion

A production-grade starter kit for multi-tenant SaaS backends, built on Django, Django REST Framework, PostgreSQL, Redis, and Celery. It is not a tutorial project — it's a foundation with tenant isolation, RBAC, subscription billing, API keys, audit logging, and background processing already wired together and tested.

Use it as the base for a new SaaS product, or as a reference for how these pieces fit together in a real system.

## Table of contents

- [Quick start](#quick-start)
- [Architecture](#architecture)
- [Multi-tenancy strategy](#multi-tenancy-strategy)
- [Security model](#security-model)
- [Database design](#database-design)
- [Caching](#caching)
- [Background processing](#background-processing)
- [Rate limiting](#rate-limiting)
- [API design](#api-design)
- [Testing](#testing)
- [Deployment](#deployment)
- [Scaling considerations](#scaling-considerations)
- [Trade-offs and what's deliberately not here](#trade-offs-and-whats-deliberately-not-here)

## Quick start

```bash
cp .env.example .env
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

The API is served at `http://localhost:8000/api/v1/`. Create your first tenant:

```bash
curl -X POST http://localhost:8000/api/v1/auth/signup/ \
  -H "Content-Type: application/json" \
  -d '{"tenant_name": "Acme Inc", "tenant_slug": "acme", "email": "founder@acme.test", "password": "a-strong-password-123"}'
```

This provisions a `Tenant`, seeds its default RBAC roles, creates the first `User` as Owner, and returns a JWT pair.

Run the test suite:

```bash
make test          # inside the running web container
# or, without Docker:
pytest
```

## Architecture

```mermaid
flowchart TB
    subgraph Client
        Browser["Browser / Mobile / CLI"]
    end

    subgraph Edge
        LB["Load balancer / reverse proxy\n(TLS termination, CORS)"]
    end

    subgraph App["Django + DRF (gunicorn, N replicas)"]
        MW["TenantResolutionMiddleware\n(subdomain / X-Tenant-ID / API key)"]
        Auth["JWT / API key authentication"]
        Perm["RBAC permission checks\n(IsTenantMember, HasTenantPermission)"]
        Views["Views / Serializers / Services"]
        MW --> Auth --> Perm --> Views
    end

    subgraph Data
        PG[("PostgreSQL\nshared schema,\ntenant_id on every row")]
        Redis[("Redis\ncache + Celery broker + result backend")]
    end

    subgraph Async
        Worker["Celery workers"]
        Beat["Celery beat\n(usage flush, key expiry)"]
    end

    Browser --> LB --> MW
    Views --> PG
    Views --> Redis
    Views -. enqueue .-> Redis
    Redis -. dequeue .-> Worker
    Worker --> PG
    Beat --> Redis
```

Every request that reaches a view has already passed through tenant resolution and (for tenant-scoped endpoints) an RBAC permission check. Views talk to the database through tenant-scoped managers that filter by the resolved tenant automatically — see [Security model](#security-model) for exactly how that's enforced and tested.

### Request lifecycle

```mermaid
sequenceDiagram
    participant C as Client
    participant MW as TenantResolutionMiddleware
    participant DRF as DRF Authentication
    participant Perm as Permission classes
    participant View as View / Service
    participant DB as PostgreSQL

    C->>MW: HTTP request (X-Tenant-ID or subdomain or X-API-Key)
    MW->>DB: Resolve Tenant by slug / api key hash
    MW->>MW: bind tenant to contextvar
    MW->>DRF: forward request
    DRF->>DB: validate JWT / API key, resolve request.user
    DRF->>Perm: run permission_classes
    Perm->>DB: check TenantMembership + Role.permissions
    alt not a member / no permission
        Perm-->>C: 403 (or 404 for object-level checks)
    else authorized
        Perm->>View: proceed
        View->>DB: query via TenantScopedManager (auto-filtered)
        View-->>C: 200 + tenant-scoped data
    end
```

The tenant is resolved once, in middleware, and bound to a `contextvars.ContextVar`. Membership is checked separately, in a DRF permission class, because Django middleware runs *before* DRF resolves `request.user` — token-based auth happens inside the view layer, not middleware. This ordering detail matters and is documented in code (`apps/core/middleware.py`, `apps/core/permissions.py`) because getting it backwards is exactly the kind of bug that silently disables tenant isolation for API clients while appearing to work in the browsable API (which uses session auth).

## Multi-tenancy strategy

Three strategies are common for multi-tenant SaaS on PostgreSQL:

| Strategy | Isolation | Operational cost | Cross-tenant queries | Chosen here |
|---|---|---|---|---|
| **Separate database per tenant** | Strongest | High — N databases to migrate, back up, monitor | Hard | No |
| **Separate schema per tenant** | Strong | Medium — N schemas, migrations run per-schema | Hard | No |
| **Shared schema, `tenant_id` column** | Enforced in application code | Low — one database, one migration path | Trivial (for admin/analytics) | **Yes** |

This kit uses the **shared-schema, discriminator-column** approach: every tenant-owned table has a `tenant_id` foreign key, and a custom manager (`TenantScopedManager`) filters every query by the tenant bound to the current request. It was chosen because:

- It scales to thousands of tenants without a linear increase in schema/database objects to manage.
- Migrations run once, not once per tenant — no risk of schema drift between tenants.
- Cross-tenant operations (internal admin tooling, usage analytics, billing reconciliation) are simple queries instead of fan-out across N connections.

The trade-off is that isolation is enforced by application code, not by the database engine. That's a real risk — a single missed `.filter(tenant=...)` can leak data — which is why this kit invests in **defense in depth** instead of a single check (see below), and ships a test suite whose entire job is to prove the boundary holds ([Testing](#testing)).

If your compliance requirements mandate physical isolation (e.g. certain healthcare or government contracts), schema-per-tenant or database-per-tenant are better fits, at the cost of the operational overhead above. The `TenantScopedModel` abstraction in `apps/core/models.py` would need to be swapped for a schema-routing database router; the rest of the application (views, serializers, RBAC) would be largely unaffected.

## Security model

Tenant isolation is enforced at **three independent layers**, so that a bug in any single layer doesn't result in a data leak:

```mermaid
flowchart LR
    A["1. ORM layer\nTenantScopedManager filters\nevery query by contextvar tenant"] --> B["2. API layer\nIsTenantMember / HasTenantPermission\nverify active TenantMembership"]
    B --> C["3. Object layer\nBelongsToRequestTenant\nrejects any object whose tenant_id\ndoesn't match the request"]
```

1. **ORM layer** — `TenantScopedManager` (`apps/core/models.py`) is the default manager on every tenant-owned model. It reads the tenant bound to the request from a `contextvars.ContextVar` and filters automatically. If no tenant is bound, it returns an **empty queryset**, not all rows — a fail-closed design, verified by `test_no_tenant_context_returns_nothing`.
2. **API layer** — `IsTenantMember` and `HasTenantPermission` (`apps/core/permissions.py`) run as DRF permission classes, after authentication has resolved `request.user`, and check that the user has an *active* `TenantMembership` in the resolved tenant — not just that the tenant id is well-formed. A valid JWT for Tenant A combined with a forged `X-Tenant-ID: tenant-b` header is rejected with 403, even though the JWT itself is genuine.
3. **Object layer** — `BelongsToRequestTenant` is applied on views that accept an object by primary key, as a second check that the fetched object's `tenant_id` matches the request's tenant. This guards against future regressions where a queryset might not be properly scoped.

Cross-tenant object access returns **404, not 403** — a deliberate choice so that a client probing sequential/guessable ids cannot distinguish "exists but not yours" from "doesn't exist" (an IDOR/enumeration mitigation).

### Other security measures

- **Password handling** — Argon2id as the primary hasher (memory-hard, GPU-resistant), with PBKDF2/bcrypt kept only for hash-compatibility with older records. Django's built-in validators enforce a 12-character minimum and reject common/numeric-only passwords.
- **JWT lifecycle** — 15-minute access tokens, 7-day refresh tokens. Refresh tokens **rotate on every use** and the previous token is **blacklisted** (`rest_framework_simplejwt.token_blacklist`), so a stolen refresh token is usable at most once before the legitimate client's next refresh invalidates it. `/auth/logout/` blacklists a token on demand.
- **API key hashing** — keys are 256-bit random tokens (`secrets.token_hex(32)`), HMAC-SHA256'd with the app secret before storage; the raw key is returned exactly once, at creation, and is unrecoverable afterward. SHA-256 (not Argon2/bcrypt) is the correct tool here because the key itself is high-entropy — unlike a human password, it can't be brute-forced regardless of hash speed — see `apps/apikeys/hashing.py` for the reasoning.
- **CORS** — deny-by-default allowlist (`CORS_ALLOWED_ORIGINS`), and `CORS_ALLOW_ALL_ORIGINS` is hard-set to `False` next to `CORS_ALLOW_CREDENTIALS = True` in settings, because that combination is what turns CORS into an open proxy for credentialed requests from any origin.
- **Audit trail** — every security- and business-relevant action (tenant creation, plan changes, member invites/removals, API key issuance/revocation, settings changes) is written to an append-only `AuditLog` table via `apps.audit.services.record_event`, immediately after the action succeeds. The audit log is tenant-scoped like everything else, and the admin interface disables add/edit on it.
- **IDOR protection** — see the three-layer model above; the test suite in `apps/core/tests/test_tenant_isolation.py` specifically drives cross-tenant requests through the API (not just the ORM) to prove object-level access is blocked, not just listing.

## Database design

```mermaid
erDiagram
    Tenant ||--o{ TenantMembership : has
    Tenant ||--o{ Team : has
    Tenant ||--o| Subscription : has
    Tenant ||--o{ APIKey : has
    Tenant ||--o{ AuditLog : has
    Tenant ||--o{ Role : defines

    User ||--o{ TenantMembership : "belongs via"
    Role ||--o{ TenantMembership : "grants"
    Role }o--o{ Permission : bundles

    Team ||--o{ TeamMembership : has
    User ||--o{ TeamMembership : "joins via"

    Plan ||--o{ Subscription : "subscribed to"

    Tenant {
        uuid id PK
        string slug UK
        string status
    }
    User {
        uuid id PK
        string email UK
        string password
    }
    TenantMembership {
        uuid id PK
        uuid user_id FK
        uuid tenant_id FK
        uuid role_id FK
        bool is_active
    }
    Role {
        uuid id PK
        uuid tenant_id FK
        string slug
    }
    Subscription {
        uuid id PK
        uuid tenant_id FK
        uuid plan_id FK
        string status
    }
    APIKey {
        uuid id PK
        uuid tenant_id FK
        string key_hash UK
        string prefix
    }
```

Notes on the design:

- **UUID primary keys** everywhere (`apps.core.models.UUIDModel`) instead of auto-incrementing integers, so tenant ids and object ids are non-sequential and non-enumerable, and so ids generated offline (e.g. by a mobile client queuing writes) never collide across tenants.
- **Soft deletion by default** (`apps.core.models.SoftDeleteModel`) — `deleted_at` instead of a hard `DELETE`, with a default manager that excludes soft-deleted rows and an explicit `all_objects` manager for when you need to see them (undelete flows, compliance holds). Tenant-scoped models combine both concerns in `TenantScopedModel`.
- **`User` is global, `TenantMembership` is the join** — a person can belong to multiple tenants (e.g. a contractor working with several customers) with a different `Role` in each, without duplicating their identity.
- **`Role` is tenant-scoped, `Permission` is global** — the catalogue of possible permissions (`apps/rbac/permission_registry.py`) is fixed and shared; which permissions a given role grants is per-tenant, so tenants can define custom roles beyond the seeded Owner/Admin/Member/Read Only defaults.
- **Indexes** are placed on every foreign key used in a hot-path filter (`tenant_id` + frequently-filtered columns, e.g. `AuditLog(tenant, action, -created_at)`), since almost every query in the system starts with "for this tenant."

## Caching

Redis backs the Django cache framework (`django-redis`) with **mandatory tenant-namespacing**: `apps/core/cache.py` prefixes every key with the current tenant id before it touches Redis, so a copy-pasted cache key literal can't accidentally mix data between tenants — the same discipline applied to the database is applied to the cache.

Usage counters (API calls, seats, teams, API keys against plan limits) are also tracked in Redis via atomic `INCR`, for cheap, high-frequency writes without hitting PostgreSQL on every request. A periodic Celery beat task (`flush_usage_counters`, every 5 minutes) persists those counters into a durable `UsageRecord` table, so usage data survives a cache eviction and can be queried/reported on without depending on Redis being warm.

## Background processing

Celery, backed by Redis as both broker and (via `django-celery-results`) result backend, with `django-celery-beat` for the periodic schedule stored in the database (editable at runtime without a redeploy).

Shipped tasks (`apps/jobs/tasks.py`):

- `send_welcome_email` — fire-and-forget notification pattern, enqueued from the signup view so the request doesn't block on an email provider call.
- `flush_usage_counters` — periodic, moves Redis usage counters into durable storage.
- `revoke_expired_api_keys` — periodic, marks expired keys as revoked so the authentication hot path only ever checks a single boolean.

In tests, `CELERY_TASK_ALWAYS_EAGER = True` runs tasks synchronously in-process — no broker required for the test suite.

## Rate limiting

DRF throttle classes (`apps/core/throttling.py`) are **tenant-scoped**, not just per-user or per-IP: `TenantScopedUserThrottle` and `TenantScopedAnonThrottle` key their Redis counters on `(tenant_id, user_id)` / `(tenant_id, ip)`, so one noisy tenant cannot exhaust the shared rate-limit budget of another tenant sharing the same infrastructure. `AuthEndpointThrottle` applies a stricter limit specifically to login/signup/refresh endpoints, to blunt credential-stuffing attempts. API-key-authenticated requests get their own scope (`APIKeyRateThrottle`) at a higher default rate, on the assumption that keys are used by machines, not humans typing.

## API design

- **Versioned by URL path** — `/api/v1/...` (`URLPathVersioning`), so a breaking v2 can be introduced without disrupting existing integrations.
- **Pagination** — page-number pagination everywhere by default (`apps/core/pagination.py`), with `count`, `total_pages`, and both navigation links in every list response.
- **Filtering** — `django-filter` + DRF's `SearchFilter`/`OrderingFilter` wired in as the default filter backends; individual views opt into `filterset_fields`.
- **Consistent error shape** — a custom exception handler (`apps/core/exceptions.py`) maps domain exceptions (like a usage-limit breach) to the right HTTP status (`402 Payment Required`) with a structured body, instead of leaking a generic 500.

## Testing

```bash
pytest                                    # full suite
pytest apps/core/tests/test_tenant_isolation.py -v   # the isolation guarantees specifically
pytest --cov --cov-report=term-missing    # with coverage
```

`apps/core/tests/test_tenant_isolation.py` is the load-bearing file in this repository. It proves — via the HTTP API, not just the ORM — that Tenant A cannot:

- list, retrieve, update, or delete Tenant B's resources (asserting **404**, not 403, to avoid existence leaks)
- read Tenant B's audit log or member list
- gain access to Tenant B by forging an `X-Tenant-ID` header on an otherwise-valid JWT (asserting **403** — a real token holder who simply isn't a member)
- use an API key issued for Tenant A to reach Tenant B's data, even when the request also carries a forged tenant header

Fixtures (`conftest.py`) spin up two fully independent tenants (`tenant_a`, `tenant_b`), each with an owner user, seeded RBAC roles, and a permissive default subscription, plus authenticated API clients for each. This suite is what caught (during development of this kit) a fail-open bug in the tenant-scoped manager and two views missing their membership check — proof that the layered model is worth having, and that isolation needs to be tested at the API layer, not assumed from the ORM design alone.

## Deployment

`docker-compose.yml` runs the full stack locally: `web` (Django dev server), `celery-worker`, `celery-beat`, `db` (Postgres), `redis`. The `Dockerfile` builds a slim, non-root production image (`gunicorn` as the WSGI server) usable as-is behind any container orchestrator (ECS, Cloud Run, Kubernetes, Nomad).

For production:

- Set `DJANGO_SETTINGS_MODULE=config.settings.prod`, which enforces HTTPS redirects, HSTS, secure cookies, and refuses to boot without a real `DJANGO_SECRET_KEY`.
- Run `web` behind a load balancer terminating TLS; `web` itself trusts `X-Forwarded-Proto` (configured via `SECURE_PROXY_SSL_HEADER`).
- Run migrations as a separate release step (`python manage.py migrate`), not inside the container's default command, so multiple `web` replicas don't race to migrate concurrently.
- `celery-worker` and `celery-beat` are separate deployable units from `web` — scale them independently based on queue depth vs. request volume.
- `.github/workflows/ci.yml` runs lint (`ruff`), type checking (`mypy` + `django-stubs`), security scanning (`bandit`, `pip-audit`), the full test suite against real Postgres/Redis services, and a Docker build — all required to pass before merge.

## Scaling considerations

- **Stateless application tier** — `web` holds no in-process session state (JWT is stateless, tenant context is per-request); scale horizontally by adding replicas behind the load balancer.
- **Database** — the shared-schema design means a single Postgres instance (with read replicas as needed) serves all tenants. `CONN_MAX_AGE` is set for persistent connections; add PgBouncer in front once replica count makes per-process connection counts a problem. Every hot query is tenant-scoped, so an index strategy centered on `(tenant_id, ...)` composite indexes goes a long way before any sharding is needed.
- **Noisy-neighbor isolation** — tenant-scoped rate limiting and tenant-scoped cache namespacing (above) mean one high-traffic tenant degrades its own experience under load, not everyone else's.
- **When shared-schema stops being enough** — if a small number of tenants grow large enough to dominate database load or have strict data-residency requirements, the natural next step is moving *those specific tenants* to dedicated databases (a hybrid model) rather than migrating the whole platform to database-per-tenant — `TenantScopedManager` would need a database router keyed on `tenant_id`, but the application code above it wouldn't change.
- **Celery** — workers scale independently of `web`; use separate queues (`-Q billing,default`) once task volume from any one domain (e.g. usage flushing) starts crowding out latency-sensitive tasks like email sending.

## Trade-offs and what's deliberately not here

- **Application-enforced isolation, not database-enforced** (e.g. Postgres Row-Level Security). RLS was considered and rejected for this kit specifically to keep the mental model in one place (Python, testable, code-reviewable) rather than split across migrations and policies; if your threat model requires isolation to hold even against a compromised application process, layer RLS policies on top of `tenant_id` as defense-in-depth — the column is already there.
- **No payment provider integration.** `Plan`/`Subscription` model the shape of billing state but don't call Stripe/Paddle/etc. — `ChangePlanView` is where a webhook handler or provider SDK call would plug in. Kept out to avoid tying the starter kit to one vendor's API.
- **No multi-region / active-active data layer.** The architecture is single-primary Postgres; multi-region active-active would need a different data layer (e.g. CockroachDB, or a deliberate per-region sharding scheme) — a significant enough architectural shift that it didn't belong in a general-purpose starter kit.
- **RBAC is role-based, not attribute-based (ABAC).** Sufficient for "can this role invite members / manage billing," not for row-level policies like "can only edit deals they created" — that layer, if needed, belongs in domain-specific permission classes built on top of the primitives here.
- **No SSO/SAML/SCIM.** JWT + API keys cover the common cases; enterprise SSO is a large enough feature area (and varies enough by provider) that it's intentionally left as an extension point rather than a leaky partial implementation.
