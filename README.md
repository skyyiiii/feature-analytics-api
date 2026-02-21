# Feature Usage Analytics API

A production-ready REST API for ingesting and analyzing feature usage events, built with FastAPI and SQLite.

**Key Features:**
- High-throughput event ingestion with batch support (10k+ events/min)
- Real-time analytics with intelligent caching (10s TTL, LRU eviction)
- Background cache maintenance worker for memory optimization
- Comprehensive health checks (liveness + readiness probes)
- PII protection via SHA-256 hashing
- Rate limiting and authentication
- 91 tests with 100% pass rate

> **⚠️ Production Deployment:** This MVP is ready for development/staging environments. For production deployment on AWS, see the comprehensive [**Production Readiness Checklist**](#-production-readiness-checklist) covering IaC (Terraform), RDS/PostgreSQL migration, Redis distributed caching, HTTPS/TLS, security hardening, CI/CD pipelines, monitoring, and complete 5-8 week implementation roadmap.

---

## 🚀 Quick Start (Docker)

```bash
# Optional: Configure environment variables (uses sensible defaults)
cp .env.example .env

# Start the API
docker compose up --build

# API available at http://localhost:8000
# Interactive docs at http://localhost:8000/docs

# Seed sample data (optional)
docker compose exec api python scripts/seed_data.py --num-events 1000 --days 7
```

**Verify it's working:**
```bash
# Health check
curl http://localhost:8000/health/ready

# Ingest an event
curl -X POST http://localhost:8000/v1/events \
  -H "Content-Type: application/json" \
  -H "X-API-Key: dev-key-12345" \
  -d '{
    "timestamp": "2026-02-15T14:30:00Z",
    "user_id": "user-123",
    "feature": "sidebar_search",
    "metadata": {"plan": "pro", "device": "mobile"}
  }'

# Query analytics
curl "http://localhost:8000/v1/analytics/usage" \
  -H "X-API-Key: dev-key-12345"
```

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                         FastAPI App                         │
├─────────────────────────────────────────────────────────────┤
│  Middleware: Auth (API Keys) | Rate Limit | Structured Logs │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌──────────────┐        ┌───────────────────────┐          │
│  │   Ingestion  │        │  Analytics Queries    │          │
│  │   /v1/events │        │  /v1/analytics/*      │          │
│  └──────┬───────┘        └───────────┬───────────┘          │
│         │                            │                      │
│         │ write                      │ read                 │
│         ▼                            ▼                      │
│  ┌──────────────┐        ┌───────────────────────┐          │
│  │ EventRepo    │◄───────┤   AnalyticsService    │          │
│  │              │ query  │   + LRU Cache (10s)   │          │
│  └──────────────┘        └───────────────────────┘          │
│                                                             │
│  ┌───────────────────────────────────────────────────────┐  │
│  │  Background: CacheMaintenanceWorker (10s interval)    │  │
│  │  - Removes expired entries                            │  │
│  │  - Logs cache metrics (hit rate, size, evictions)     │  │
│  └───────────────────────────────────────────────────────┘  │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ▼
              ┌──────────────────────┐
              │   SQLite (WAL mode)  │
              │   - events table     │
              │   - 7 indexes        │
              └──────────────────────┘
```

**Design Principles:**
- **TTL-based caching:** Analytics cache expires after 10 seconds (no write invalidation for write-heavy workload)
- **Async-first:** All I/O operations use async/await for concurrency
- **Graceful degradation:** Readiness probe reports degraded (503) if DB/cache unhealthy, but liveness stays up
- **Observability:** Cache metrics (hit rate, evictions, expirations) logged by background worker

---

## 📋 API Reference

### Authentication

All endpoints except `/health/*` and `/docs` require API key authentication:

```bash
# Include in request headers
-H "X-API-Key: your-api-key-here"
```

**API Keys Configuration:**
```bash
# Format: "key1:scope1,scope2;key2:scope3"
API_KEYS="dev-key-12345:ingest,analytics;readonly-key:analytics"
```

Scopes:
- `ingest` - POST to `/v1/events`
- `analytics` - GET on `/v1/analytics/*`

---

### Event Ingestion

#### POST `/v1/events` - Ingest Events

**Single Event:**
```bash
curl -X POST http://localhost:8000/v1/events \
  -H "Content-Type: application/json" \
  -H "X-API-Key: dev-key-12345" \
  -d '{
    "timestamp": "2025-01-15T14:30:00Z",
    "user_id": "user-123",
    "feature": "export_pdf",
    "metadata": {"plan": "enterprise", "device": "web"}
  }'
```

**Batch Events (max 1000):**
```bash
curl -X POST http://localhost:8000/v1/events \
  -H "Content-Type: application/json" \
  -H "X-API-Key: dev-key-12345" \
  -d '[
    {"timestamp": "2026-02-15T14:30:00Z", "user_id": "user-1", "feature": "sidebar_search", "metadata": {"plan": "free"}},
    {"timestamp": "2026-02-15T14:31:00Z", "user_id": "user-2", "feature": "dashboard_open", "metadata": {"device": "mobile"}}
  ]'
```

**Response:**
```json
{
  "accepted": 2,
  "rejected": 0,
  "results": [
    {"index": 0, "status": "accepted"},
    {"index": 1, "status": "accepted"}
  ]
}
```

**Partial Success (some events fail validation):**
```json
{
  "accepted": 1,
  "rejected": 1,
  "results": [
    {"index": 0, "status": "accepted"},
    {"index": 1, "status": "rejected", "error": "timestamp: Timestamp cannot be in the future"}
  ]
}
```

**Validation Rules:**
- `timestamp`: ISO 8601 UTC, not in future, not older than 365 days
- `user_id`: 1-255 characters, required
- `feature`: 1-100 characters, required
- `metadata`: Optional JSON object with `plan` and `device` extracted for filtering

**Rate Limit:** 10,000 requests/min per IP

---

### Analytics Queries

All analytics endpoints support these **common filters**:

| Parameter | Type | Description | Example |
|-----------|------|-------------|---------|
| `feature` | string | Filter by feature name | `sidebar_search` |
| `plan` | string | Filter by plan | `pro`, `enterprise` |
| `device` | string | Filter by device | `web`, `mobile`, `tablet` |
| `start_date` | ISO date | Start date (inclusive) | `2025-01-01` |
| `end_date` | ISO date | End date (inclusive) | `2025-01-31` |
| `time_start` | HH:MM | Daily time window start | `06:00` (6 AM UTC) |
| `time_end` | HH:MM | Daily time window end | `18:00` (6 PM UTC) |

**Cache Behavior:**
- All analytics queries are cached for 10 seconds (configurable via CACHE_TTL_SECONDS)
- Data may be up to 10 seconds stale (optimized for write-heavy workloads)
- Cache expires naturally via TTL (no write invalidation)
- Cache metrics available via `/health/ready` endpoint

---

#### GET `/v1/analytics/usage` - Total Event Count

```bash
# All events
curl "http://localhost:8000/v1/analytics/usage" \
  -H "X-API-Key: dev-key-12345"

# Filtered: pro plan, business hours (6 AM - 6 PM UTC)
curl "http://localhost:8000/v1/analytics/usage?plan=pro&time_start=06:00&time_end=18:00" \
  -H "X-API-Key: dev-key-12345"
```

**Response:**
```json
{
  "total_events": 42501,
  "filters": {"plan": "pro", "time_start": "06:00", "time_end": "18:00"}
}
```

---

#### GET `/v1/analytics/unique-users` - Unique User Count

```bash
curl "http://localhost:8000/v1/analytics/unique-users?device=mobile&start_date=2025-01-01" \
  -H "X-API-Key: dev-key-12345"
```

**Response:**
```json
{
  "unique_users": 1247,
  "filters": {"device": "mobile", "start_date": "2025-01-01"}
}
```

---

#### GET `/v1/analytics/top-features` - Most Used Features

```bash
curl "http://localhost:8000/v1/analytics/top-features?limit=5&plan=enterprise" \
  -H "X-API-Key: dev-key-12345"
```

**Response:**
```json
{
  "top_features": [
    {"feature": "dashboard_open", "count": 8924},
    {"feature": "sidebar_search", "count": 7213},
    {"feature": "export_pdf", "count": 4501},
    {"feature": "chart_create", "count": 3892},
    {"feature": "report_share", "count": 2764}
  ],
  "limit": 5,
  "filters": {"plan": "enterprise"}
}
```

---

#### GET `/v1/analytics/breakdown` - Breakdown by Dimension

```bash
# By plan
curl "http://localhost:8000/v1/analytics/breakdown?dimension=plan" \
  -H "X-API-Key: dev-key-12345"

# By device, filtered by feature
curl "http://localhost:8000/v1/analytics/breakdown?dimension=device&feature=export_pdf" \
  -H "X-API-Key: dev-key-12345"
```

**Response:**
```json
{
  "dimension": "plan",
  "breakdown": [
    {"value": "free", "count": 25443},
    {"value": "pro", "count": 12876},
    {"value": "enterprise", "count": 4182}
  ],
  "filters": {}
}
```

**Rate Limit:** 100 requests/min per IP

---

### Health & Observability

#### GET `/health/live` - Liveness Probe

Simple check that the application is running. Always returns 200 if process is alive.

```bash
curl http://localhost:8000/health/live
```

**Response:**
```json
{"status": "ok"}
```

**Use Case:** Kubernetes liveness probe - restart pod if fails

---

#### GET `/health/ready` - Readiness Probe

Comprehensive health check with database, cache, and worker status.

```bash
curl http://localhost:8000/health/ready
```

**Response (200 OK - Healthy):**
```json
{
  "status": "ok",
  "checks": {
    "db": "ok",
    "cache": "ok",
    "worker": "running"
  },
  "cache_stats": {
    "size": 42,
    "max_size": 1000,
    "hits": 1847,
    "misses": 234,
    "hit_rate_pct": 88.75,
    "evictions": 3,
    "expirations": 127,
    "ttl_seconds": 300
  }
}
```

**Response (503 Service Unavailable - Degraded):**
```json
{
  "status": "degraded",
  "checks": {
    "db": "degraded",
    "cache": "ok",
    "worker": "stopped"
  },
  "cache_stats": {...}
}
```

**Use Case:**
- Kubernetes readiness probe - remove from load balancer if degraded
- Monitoring - alert if status != "ok"
- Observability - track cache hit rate and eviction patterns

---

## 💾 Data Model

### Database Schema

```sql
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,                    -- ISO 8601 UTC
    received_at TEXT NOT NULL,                  -- Ingestion time
    user_id_hash TEXT NOT NULL,                 -- SHA-256 of user_id
    feature TEXT NOT NULL,
    plan TEXT,                                  -- Extracted from metadata
    device TEXT,                                -- Extracted from metadata
    metadata_json TEXT,                         -- Full metadata as JSON
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Performance indexes
CREATE INDEX idx_events_timestamp ON events(timestamp);
CREATE INDEX idx_events_user_id_hash ON events(user_id_hash);
CREATE INDEX idx_events_feature ON events(feature);
CREATE INDEX idx_events_created_at ON events(created_at);
CREATE INDEX idx_events_plan ON events(plan) WHERE plan IS NOT NULL;        -- Partial index
CREATE INDEX idx_events_device ON events(device) WHERE device IS NOT NULL;  -- Partial index
CREATE INDEX idx_events_composite ON events(timestamp, feature);            -- Composite index
```

**Design Decisions:**
- **7 strategic indexes** - Optimized for common analytics query patterns
- **Partial indexes** - `plan` and `device` only index non-NULL values (space-efficient)
- **Composite index** - `(timestamp, feature)` optimizes date range + feature queries
- **Hot columns extracted:** `plan` and `device` indexed separately for fast filtering
- **Flexible metadata:** Full JSON preserved for future dimensions without schema changes
- **PII hashing:** `user_id` hashed before storage (SHA-256 in MVP, HMAC-SHA256 in production)
- **SQLite WAL mode:** Allows concurrent reads during writes

---

## ⚙️ Configuration

> **Production Note:** For production deployments, use AWS Secrets Manager or Systems Manager Parameter Store instead of environment variables. See [Production Readiness Checklist - Secrets Management](#4-secrets-management).

Environment variables (set in `.env` or `docker-compose.yml`):

```bash
# Database
DATABASE_URL=sqlite:///./data/events.db
DB_PATH=/app/data/events.db

# Logging
LOG_LEVEL=INFO                              # DEBUG, INFO, WARNING, ERROR

# Authentication
API_KEYS="dev-key-12345:ingest,analytics;readonly-key:analytics"
API_KEY_HEADER=X-API-Key

# Rate Limiting
MAX_BATCH_SIZE=1000                         # Max events per batch request
INGEST_RATE_LIMIT_PER_MIN=10000             # Ingest endpoint
ANALYTICS_RATE_LIMIT_PER_MIN=100            # Analytics endpoints

# Cache
CACHE_ENABLED=true                          # Enable/disable caching
CACHE_TTL_SECONDS=10                        # 10 seconds (MVP demo, write-heavy workload)
CACHE_MAX_SIZE=1000                         # LRU eviction threshold

# Background Worker
WORKER_ENABLED=true                         # Cache maintenance worker
WORKER_INTERVAL_SECONDS=10                  # Cleanup interval (matches TTL)

# Data Retention
PII_RETENTION_DAYS=90                       # Delete hashed user_id
EVENT_RETENTION_DAYS=365                    # Delete old events
```

**Production Recommendations:**
- Set `LOG_LEVEL=WARNING` to reduce log volume
- Use HMAC-SHA256 for user_id hashing with secret key
- Increase `CACHE_MAX_SIZE` if you have memory headroom
- Set `WORKER_INTERVAL_SECONDS` to match or be 2x `CACHE_TTL_SECONDS` for efficient cleanup

---

## 📊 Performance & Scale

### MVP Performance Targets

| Metric | Target | Notes |
|--------|--------|-------|
| **Write Throughput** | 10k events/min | Single instance, batch inserts |
| **Read Latency (P50)** | < 50ms | With cache hit |
| **Read Latency (P99)** | < 500ms | Cache miss, indexed queries |
| **Cache Hit Rate** | > 80% | For analytics queries |
| **Max Batch Size** | 1000 events | Per request |
| **Concurrent Users** | 100+ | Async FastAPI + SQLite WAL |

### SLOs (Production)

| Service Level Objective | Target |
|--------------------------|--------|
| **Availability** | 99.9% uptime (8.7 hrs downtime/year) |
| **Write Durability** | 99.99% (no data loss after 200 OK) |
| **Read Consistency** | Eventual (up to 10s cache staleness) |
| **API Latency** | P95 < 200ms, P99 < 1s |

### Scaling Considerations

**Current Limits (SQLite MVP):**
- **Storage:** Up to ~1TB before performance degradation
- **Write bottleneck:** Single-writer limitation (~10k writes/min sustained)
- **Horizontal scaling:** Not supported (in-memory cache, file-based DB)

**When to Migrate:**
- Sustained >50k events/min
- Need multi-region deployment
- Storage approaching 500GB
- Require < 50ms P99 read latency

**Migration Path:**

| Component | MVP | Production |
|-----------|-----|------------|
| **Database** | SQLite + WAL | PostgreSQL (general) / TimescaleDB (time-series) / ClickHouse (analytics) |
| **Cache** | In-memory LRU | Redis cluster with smart invalidation |
| **Write Path** | Sync writes | Async queue (SQS/Kafka) → batch workers |
| **Read Path** | On-demand + cache | Materialized views / pre-aggregation |
| **Horizontal** | Single instance | Load balancer → multi-instance pool |
| **Regional** | Single region | Multi-region with event replication |

---

## 🔒 Security & Privacy

> **Note:** This section covers MVP security features. For comprehensive production security requirements (HTTPS/TLS, security headers, CORS, secrets management, WAF), see [Production Readiness Checklist](#-production-readiness-checklist).

### PII Protection

**User ID Hashing:**
- MVP: SHA-256 hash before storage
- Production: HMAC-SHA256 with secret key (prevents rainbow table attacks)
- Retention: Hashes deleted after 90 days (configurable via `PII_RETENTION_DAYS`)

**Example:**
```python
# Raw user_id never persisted
user_id = "user-123"
user_id_hash = hashlib.sha256(user_id.encode()).hexdigest()
# Stored: "a665a45920422f9d417e4867efdc4fb8a04a1f3fff1fa07e998e86f7f7a27ae3"
```

### Authentication

**MVP:** API Key via `X-API-Key` header
- Keys configured via environment variable
- Scope-based permissions (ingest, analytics)
- Per-endpoint validation in middleware

**Production:**
- OAuth2 / JWT tokens
- Role-based access control (RBAC)
- Short-lived tokens with refresh mechanism
- Audit logging of all authenticated requests

### Rate Limiting

**MVP:** In-memory token bucket per IP
- Ingest: 10,000 req/min
- Analytics: 100 req/min

**Production:**
- Redis-based distributed rate limiting
- Per-user/per-API-key limits
- Exponential backoff on abuse detection

### Data Retention

Automated cleanup jobs (not implemented in MVP):
```sql
-- Delete old PII hashes (90 days)
DELETE FROM events WHERE timestamp < date('now', '-90 days');

-- Delete old events (365 days)
DELETE FROM events WHERE timestamp < date('now', '-365 days');
```

---

## 📈 Observability

### Structured Logging

All logs output as JSON with:
- `timestamp`: ISO 8601 UTC
- `level`: DEBUG, INFO, WARNING, ERROR
- `message`: Human-readable message
- `request_id`: Unique per request (for tracing)
- `method`, `path`, `status_code`: HTTP details
- `duration_ms`: Request duration

**Example:**
```json
{
  "timestamp": "2025-01-15T14:30:00.123Z",
  "level": "INFO",
  "message": "Request completed",
  "request_id": "abc123",
  "method": "POST",
  "path": "/v1/events",
  "status_code": 200,
  "duration_ms": 12.3
}
```

### Metrics (via Health Endpoint)

Cache metrics exposed via `/health/ready`:
- `size`: Current cache entries
- `hits`, `misses`: Request counters
- `hit_rate_pct`: Cache efficiency
- `evictions`: LRU removals
- `expirations`: TTL removals

**Background Worker Logs:**
```json
{
  "timestamp": "2025-01-15T14:31:00Z",
  "level": "INFO",
  "message": "Cache maintenance completed",
  "worker": "cache_maintenance",
  "expired_removed": 23,
  "cache_size": 487,
  "hit_rate": 87.2
}
```

### Production Monitoring Stack

**AWS CloudWatch** (fully managed monitoring)

- **Logs:** CloudWatch Logs for application logs (structured JSON), log groups per environment
  - Log filters for error patterns, rate limit events, slow queries
  - Log Insights queries for debugging and analytics
- **Metrics:** CloudWatch Metrics for custom application metrics
  - Cache hit rate, cache size, expired entries
  - Request throughput (events/sec, analytics queries/sec)
  - Latency percentiles (p50, p95, p99)
  - Error rates, rate limit counters
  - Database connection pool stats
- **Dashboards:** CloudWatch Dashboards for real-time visualization
  - System health: request rate, error rate, latency
  - Cache performance: hit rate, size, evictions
  - Database: query times, connection pool, WAL size
  - Rate limiting: per-key usage, throttled requests
- **Alarms:** CloudWatch Alarms with SNS notifications / PagerDuty integration
  - Health check failures (triggers ECS/Lambda restart)
  - Cache hit rate < 70% (may need cache tuning)
  - P99 latency > 1s (performance degradation)
  - Error rate > 1% (application issues)
  - Rate limit exceeded > 1000/min (potential abuse)

---

## 🛠️ Tradeoffs & Design Decisions

### 1. SQLite vs PostgreSQL
**Choice:** SQLite with WAL mode
**Rationale:** Simpler deployment, no separate DB server, sufficient for 10k-50k events/min
**Limitation:** Single-writer bottleneck, no horizontal scaling
**When to migrate:** Sustained >50k events/min or need multi-instance

### 2. Synchronous vs Async Ingestion
**Choice:** Synchronous writes (client waits for DB commit)
**Rationale:** Immediate consistency, simpler code, lower latency for moderate load
**Limitation:** Couples API response time to DB write latency
**When to migrate:** Need >100k events/min or buffering during traffic spikes

### 3. On-Demand Queries vs Pre-Aggregation
**Choice:** On-demand queries with caching
**Rationale:** Always fresh data, simpler implementation, cache hit rate >80%
**Limitation:** Slower queries on large datasets (mitigated by cache + indexes)
**When to migrate:** P99 latency >1s or storage >500GB

### 4. In-Memory Cache vs Redis
**Choice:** In-memory LRU cache with TTL
**Rationale:** No external dependencies, good for single instance, low latency
**Limitation:** Not shared across instances, lost on restart
**When to migrate:** Horizontal scaling or need persistent cache

### 5. TTL-Only Cache vs Write-Invalidation
**Choice:** TTL-based expiration (10s) with no write invalidation
**Rationale:** Write-heavy workloads make write-invalidation ineffective; TTL-only maximizes cache hit rate
**Tradeoff:** Data may be up to 10s stale (acceptable for analytics use case)
**Alternative:** Write-through invalidation only viable for read-heavy, write-light workloads

### 6. Background Worker vs Lazy Expiration
**Choice:** Background worker cleanups every 10s (matches TTL)
**Rationale:** Prevents memory bloat, predictable memory usage, observability, prompt cleanup
**Limitation:** Uses one async task (minimal overhead)
**Alternative:** Lazy expiration (remove on access) - simpler but unpredictable memory

---

## ✅ Production Readiness Checklist

This section provides a comprehensive gap analysis and path to production for enterprise deployment.

### Current State: MVP Ready for Development/Staging

**What's Production-Ready:**
- ✅ Core API functionality (ingestion + analytics)
- ✅ Authentication & authorization (API key with scopes)
- ✅ Rate limiting (per-API-key token bucket)
- ✅ PII protection (SHA-256 hashing)
- ✅ Health checks (liveness + readiness probes)
- ✅ Structured logging (JSON format with request IDs)
- ✅ Caching layer (in-memory LRU with TTL)
- ✅ Background worker (cache maintenance)
- ✅ Database optimization (WAL mode, 7 indexes)
- ✅ Input validation (Pydantic models)
- ✅ Error handling (graceful degradation)
- ✅ Test coverage (91 tests, 100% pass rate)
- ✅ Load testing baseline (scripts/load_test.py)
- ✅ Documentation (comprehensive README)

### 🔴 Critical Gaps (Must-Have Before Production)

#### 1. Infrastructure as Code
**Gap:** Manual Docker deployment
**Solution:** AWS CDK (Python) for automated infrastructure
**Components:** VPC (3 AZs), ECS Fargate, RDS PostgreSQL Multi-AZ, ElastiCache Redis, ALB with ACM certificate, WAF v2, CloudWatch alarms, Secrets Manager
**Effort:** 1-2 weeks

#### 2. HTTPS/TLS Configuration
**Gap:** HTTP only (no encryption in transit)
**Solution:** ACM certificate + ALB SSL termination (TLS 1.2+)
**Components:** Request ACM cert, configure ALB listener port 443, HTTP→HTTPS redirect
**Effort:** 2-3 days

#### 3. Security Headers & CORS
**Gap:** Missing security headers, no CORS configuration
**Solution:** Add middleware for security headers + CORS
**Components:** HSTS, CSP, X-Frame-Options, X-XSS-Protection, CORS with specific origins
**Effort:** 1-2 days

#### 4. Secrets Management
**Gap:** Environment variables (not rotatable, visible in logs)
**Solution:** AWS Secrets Manager integration
**Components:** Store DB credentials, API keys, HMAC secrets in Secrets Manager; fetch at runtime via boto3
**Effort:** 2-3 days

#### 5. Database Migration
**Gap:** SQLite (single-writer, not horizontally scalable)
**Solution:** RDS PostgreSQL Multi-AZ with connection pooling
**Components:** Migrate to asyncpg, update queries (parameterized), enable automated backups, connection pool (10-20 connections)
**Effort:** 3-5 days

#### 6. CI/CD Pipeline
**Gap:** No automated testing/deployment
**Solution:** AWS CodePipeline + CodeBuild + CodeDeploy
**Components:** CodeCommit/GitHub source, CodeBuild for tests + security scans (Bandit, Safety, Trivy), ECR image push, ECS blue/green deployment with automatic rollback
**Alternative:** GitHub Actions (if preferred over CodePipeline)
**Effort:** 3-5 days

#### 7. Distributed Rate Limiting
**Gap:** In-memory token bucket (single instance only)
**Solution:** Redis-backed rate limiting with Lua scripts
**Components:** ElastiCache Redis, atomic token bucket implementation, shared state across ECS tasks
**Effort:** 2-3 days

---

### 🟡 High Priority (Strongly Recommended)

#### 8. Request/Response Timeouts
**Gap:** No explicit timeout enforcement
**Solution:** Timeout middleware (30s request timeout) + asyncpg query timeout (30s)
**Effort:** 1 day

#### 9. Database Backup Strategy
**Gap:** No automated backups
**Solution:** Enable RDS automated backups (7-30 day retention), point-in-time recovery, S3 snapshots (90 days), cross-region replication
**Effort:** 1 day (configuration only)

#### 10. Monitoring & Alerting
**Gap:** Basic health checks only
**Solution:** CloudWatch dashboards, alarms, metric filters, AWS X-Ray tracing
**Components:**
- Dashboards: ALB metrics (request count, p50/p95/p99 latency), ECS metrics (CPU/memory), custom metrics (cache hit rate, errors)
- Alarms: High 5XX rate, high latency, low cache hit rate, low task count
- X-Ray: Distributed tracing for request flows
- Container Insights: Enabled on ECS cluster
**Effort:** 2-3 days

#### 11. Audit Logging
**Gap:** Request logging only
**Solution:** Audit middleware for compliance tracking
**Components:** Log all authenticated requests with API key, IP, user agent, request/response details to dedicated CloudWatch Logs stream
**Effort:** 1-2 days

#### 12. Schema Migration Management
**Gap:** init_db.py (no version control)
**Solution:** Alembic for database migrations
**Components:** Version-controlled migrations, rollback capability, migration history tracking
**Effort:** 2-3 days

### 🟢 Medium Priority (Post-Launch Improvements)

#### 13. Container Image Scanning
- Integrate Trivy/Snyk in CI/CD
- Scan for vulnerabilities before pushing to ECR
- Fail builds on critical CVEs

#### 14. Request Body Size Limits
**Solution:** Configure FastAPI max_request_size (1MB limit) to prevent DoS attacks

#### 15. WAF Rules (AWS WAF - Already in CDK Stack)
- Rate limiting (additional layer)
- SQL injection protection
- XSS protection
- Geographic blocking (if applicable)

#### 16. Multi-Region Deployment
- Active-active across 2+ AWS regions
- Route 53 health checks + failover
- Cross-region RDS read replicas
- Redis global datastore

#### 17. Auto-Scaling Policies (Already in CDK Stack)
**Implemented:** CPU-based scaling (70% target, 2-10 tasks)
**Enhancement:** Add memory-based scaling, ALB request count scaling, custom metric scaling

#### 18. Runbook & Playbooks
Create operational documentation:
- `docs/runbook.md` - Incident response procedures
- `docs/deployment.md` - Deployment procedures
- `docs/rollback.md` - Rollback procedures
- `docs/disaster-recovery.md` - DR procedures

### 🔵 Low Priority (Nice to Have)

#### 19. Performance Testing (Continuous)
- Integrate load testing in CI/CD
- K6 or Locust for continuous benchmarking
- Performance regression detection

#### 20. A/B Testing Framework
- Feature flags for gradual rollouts
- LaunchDarkly or AWS AppConfig integration

#### 21. GraphQL API (Alternative)
- Consider GraphQL for flexible querying
- Reduce over-fetching in analytics endpoints

#### 22. Real-Time Analytics (Streaming)
- Amazon Kinesis for event streaming
- Lambda for real-time aggregation
- DynamoDB for hot data

### Implementation Roadmap

**Phase 1: Security & Infrastructure (2-3 weeks)**
1. AWS CDK IaC setup (VPC, ECS, RDS, Redis, ALB, WAF)
2. HTTPS/TLS with ACM
3. Security headers + CORS middleware
4. Secrets Manager integration
5. PostgreSQL migration + asyncpg connection pooling

**Phase 2: CI/CD & Observability (1-2 weeks)**
6. AWS CodePipeline + CodeBuild (or GitHub Actions)
7. ECR image scanning + ECS blue/green deployment
8. CloudWatch dashboards + alarms + X-Ray tracing
9. Audit logging
10. Database backups

**Phase 3: Scalability & Reliability (1-2 weeks)**
9. Redis distributed rate limiting
10. Request/response timeouts
11. Alembic schema migrations
12. Load testing at production scale

**Phase 4: Polish & Documentation (1 week)**
13. Operational runbooks + playbooks
14. Container image scanning (Trivy)
15. Request body size limits
16. Final security audit

**Total Timeline:** 5-8 weeks to production-ready

---

## 🧪 Testing

```bash
# Run all tests (91 tests)
docker compose exec api pytest

# Run with coverage report
docker compose exec api pytest --cov=app --cov-report=html

# Run specific test suite
docker compose exec api pytest tests/integration/test_events_api.py -v

# Run cache-specific tests
docker compose exec api pytest tests/unit/test_cache_service.py tests/unit/test_worker.py -v
```

**Test Coverage:**
- **Unit Tests (33):** Models, cache service, background worker, utilities
- **Integration Tests (58):** API endpoints, database, cache behavior, health checks
- **Total:** 91 tests, 100% pass rate

**Test Isolation:**
- Fresh database for each test module
- Cache cleared before each test
- No shared state between tests

---

## 🚀 Local Load Baseline

A lightweight load test tool for baseline benchmarking on local Docker environments.

**Purpose:**
- Measure cache effectiveness (analytics query performance)
- Benchmark ingestion throughput under concurrency
- Establish baseline metrics for local development

**Important:** This is a **local Docker baseline tool**, NOT a production benchmark. Results vary by machine specs and Docker resource allocation.

### Quick Start

```bash
# Run all scenarios (100 requests each, 10 concurrent)
docker compose exec api python scripts/load_test.py

# Analytics only (cache effectiveness test)
docker compose exec api python scripts/load_test.py --scenario analytics --requests 200

# Ingestion only (concurrent writes)
docker compose exec api python scripts/load_test.py --scenario ingest --requests 50 --concurrency 5

# Mixed workload (80% ingestion, 20% analytics)
docker compose exec api python scripts/load_test.py --scenario mixed --duration 30
```

### Scenarios

**1. Analytics Repeated Query (Cache Effectiveness)**
- Repeatedly calls the same analytics endpoint
- Measures cold vs. warm query latency
- Demonstrates cache speedup (typically 10-50x)

**2. Ingestion Burst (Concurrent Writes)**
- Sends concurrent POST /v1/events requests
- Tests SQLite write concurrency (single-writer limitation)
- Measures throughput and latency under load

**3. Mixed Workload**
- 80% ingestion + 20% analytics queries
- Tests write-heavy concurrent patterns (realistic for event ingestion workload)
- Duration-based (run for N seconds)

### CLI Options

```bash
python scripts/load_test.py [OPTIONS]

Options:
  --base-url URL          API base URL (default: http://localhost:8000)
  --api-key KEY           API key (default: dev-key-12345)
  --scenario SCENARIO     analytics|ingest|mixed|all (default: all)
  --requests N            Total requests per scenario (default: 100)
  --concurrency N         Concurrent requests (default: 10)
  --batch-size N          Events per batch for ingestion (default: 1)
  --duration N            Duration in seconds for mixed scenario (default: 10)
```

### Example Output

```
============================================================
Scenario: Analytics Repeated Query (Cache Effectiveness)
============================================================
Total Requests:    100
Success:           100
Errors:            0
Elapsed:           2.34s
Requests/sec:      42.74

Latency (ms):
  Min:             8.23
  Average:         23.45
  p50:             12.67
  p95:             89.12
  Max:             145.32

Cache Effectiveness:
  Cold (1st request):  145.32ms
  Warm (avg 2+):       15.42ms
  Speedup:             9.42x
```

### Interpreting Results

**Analytics Performance:**
- **Cold query** (first request): 50-200ms (cache miss + DB query)
- **Warm query** (cached): 5-20ms (in-memory cache hit)
- **Speedup:** 10-50x typical (depends on query complexity)
- **Takeaway:** Cache is highly effective for repeated queries

**Ingestion Throughput:**
- **Single-event**: ~200-500 requests/sec (SQLite single-writer)
- **Batch (10 events)**: ~2,000-5,000 events/sec
- **Concurrency limit:** SQLite single-writer = limited scaling
- **Takeaway:** Batching improves throughput; horizontal scaling requires PostgreSQL

**Expected Baselines (Docker on typical laptop):**
| Metric | Expected Range | Notes |
|--------|----------------|-------|
| Analytics (warm) | 5-20ms | Cache hit |
| Analytics (cold) | 50-200ms | Cache miss |
| Ingestion (single) | 200-500 req/s | SQLite limit |
| Ingestion (batch 10) | 2k-5k events/s | More efficient |

### What This Proves

✅ **Cache works** - Warm queries are 10-50x faster
✅ **Concurrency works** - API handles concurrent requests
✅ **Batching helps** - Batch ingestion improves throughput
✅ **SQLite viable** - Sufficient for 10k-50k events/min

### What This Does NOT Prove

❌ Production performance at scale
❌ Multi-instance horizontal scaling
❌ Network latency in real deployments
❌ Performance on production hardware
❌ Behavior under sustained load (hours/days)

**Use Case:** Local development confidence + baseline metrics for comparing changes.

---

## 🔧 Local Development

```bash
# Clone repository
git clone <repo-url>
cd tmobile

# Install dependencies
pip install -r requirements.txt

# Initialize database
python scripts/init_db.py

# Seed sample data
python scripts/seed_data.py --num-events 1000 --days 7 --seed 11

# Run server with auto-reload
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Run tests
pytest

# View coverage
pytest --cov=app --cov-report=html
open htmlcov/index.html
```

**Seed Data Script:**
```bash
# Generate 10,000 events over 30 days
python scripts/seed_data.py --num-events 10000 --days 30

# Features:
# - Realistic distribution (business hours, popular features)
# - 100 unique users
# - Multiple plans (free, pro, enterprise)
# - Multiple devices (web, mobile, tablet)
```

---

## 🐛 Troubleshooting

### Database Locked Errors
```bash
# Verify WAL mode is enabled
sqlite3 /app/data/events.db "PRAGMA journal_mode;"
# Should return: wal

# If not, re-initialize
python scripts/init_db.py
```

### High Memory Usage
```bash
# Check cache size
curl http://localhost:8000/health/ready | jq '.cache_stats'

# Reduce cache size in docker-compose.yml
CACHE_MAX_SIZE=100
CACHE_TTL_SECONDS=10
```

### Low Cache Hit Rate
```bash
# Check metrics
curl http://localhost:8000/health/ready | jq '.cache_stats.hit_rate_pct'

# Increase TTL (trades freshness for hit rate)
CACHE_TTL_SECONDS=120       # 2 minutes

# Increase cache size (prevents LRU eviction)
CACHE_MAX_SIZE=5000
```

### Worker Not Running
```bash
# Check health endpoint
curl http://localhost:8000/health/ready | jq '.checks.worker'

# Enable worker in config
WORKER_ENABLED=true

# Check logs for errors
docker compose logs api | grep "worker"
```

---

## 📂 Project Structure

```
tmobile/
├── app/
│   ├── main.py                     # FastAPI application + lifespan (worker startup)
│   ├── config.py                   # Environment configuration
│   ├── database.py                 # SQLite connection with WAL mode
│   ├── worker.py                   # Background cache maintenance worker
│   ├── models/
│   │   ├── event.py                # Event validation models (Pydantic)
│   │   └── analytics.py            # Analytics response models
│   ├── routers/
│   │   ├── events.py               # POST /v1/events (with cache invalidation)
│   │   ├── analytics.py            # GET /v1/analytics/* (with caching)
│   │   └── health.py               # GET /health/live, /health/ready
│   ├── services/
│   │   ├── cache_service.py        # LRU cache with TTL + metrics
│   │   └── analytics_service.py    # Analytics business logic
│   ├── repositories/
│   │   ├── event_repository.py     # Event DB operations
│   │   └── analytics_repository.py # Analytics DB queries
│   └── middleware/
│       ├── auth.py                 # API key authentication
│       ├── rate_limit.py           # Token bucket rate limiting
│       └── logging.py              # Structured JSON logging
├── tests/
│   ├── unit/                       # 33 unit tests
│   │   ├── test_cache_service.py   # Cache behavior (hits, misses, eviction, TTL)
│   │   ├── test_worker.py          # Background worker lifecycle
│   │   ├── test_event_models.py    # Pydantic validation
│   │   └── ...
│   └── integration/                # 58 integration tests
│       ├── test_events_api.py      # Event ingestion API
│       ├── test_analytics_api.py   # Analytics queries API
│       ├── test_health_endpoints.py # Health checks
│       ├── test_cache_behavior.py  # Cache invalidation, TTL
│       └── ...
├── scripts/
│   ├── init_db.py                  # Create tables + indexes
│   ├── seed_data.py                # Generate realistic sample data
│   └── BASELINE_VERIFICATION.sh    # Manual API smoke tests
├── migrations/
│   └── 001_create_events_table.sql # Database schema
├── docker-compose.yml              # Docker orchestration
├── Dockerfile                      # Container build
├── requirements.txt                # Python dependencies
├── pytest.ini                      # Test configuration
├── .dockerignore                   # Docker build exclusions
└── README.md                       # This file
```

---

## 📝 Reviewer Notes

### What to Test First

1. **Health Checks (no auth required):**
   ```bash
   curl http://localhost:8000/health/live
   curl http://localhost:8000/health/ready
   ```

2. **Seed Data & Query:**
   ```bash
   docker compose exec api python scripts/seed_data.py --num-events 500 --days 7

   curl "http://localhost:8000/v1/analytics/usage" -H "X-API-Key: dev-key-12345"
   curl "http://localhost:8000/v1/analytics/top-features?limit=5" -H "X-API-Key: dev-key-12345"
   ```

3. **Run Baseline Verification:**
   ```bash
   docker compose exec api bash scripts/BASELINE_VERIFICATION.sh
   # Should pass all 9 tests
   ```

4. **Run Full Test Suite:**
   ```bash
   docker compose exec api pytest -v
   # 91 tests should pass
   ```

### Key Features to Evaluate

1. **Batch Ingestion with Partial Success:**
   - Submit batch with some invalid events
   - Verify valid events are accepted, invalid are rejected with specific errors
   - Check response includes per-item status

2. **Cache Behavior:**
   - Query analytics twice → second should be faster (cache hit)
   - Query remains cached for 10 seconds (TTL-based, not invalidated by writes)
   - Wait 10+ seconds → cache expires
   - Check `/health/ready` for cache metrics (hit rate, evictions)

3. **Background Worker:**
   - Check logs for "Cache maintenance completed" every 10 seconds
   - Verify cache metrics logged (expired_removed, cache_size, hit_rate)

4. **Time Filters:**
   - Query with `time_start=06:00&time_end=18:00` (business hours)
   - Verify only events in that daily window are counted

5. **Rate Limiting:**
   - Rapidly hit analytics endpoint (>100 req/min)
   - Should return 429 Too Many Requests

### Design Highlights

- **Production-ready patterns:** Structured logging, health checks, graceful shutdown, observability
- **Performance:** Caching, background maintenance, indexed queries, async I/O
- **Reliability:** Batch partial validation, write-through cache invalidation, comprehensive tests
- **Security:** PII hashing, API key auth, rate limiting
- **Scalability:** Clear migration path documented (SQLite → PostgreSQL/ClickHouse)

### Known Limitations (by Design)

- **SQLite single-writer:** Max ~10k writes/min sustained
- **In-memory cache:** Not shared across instances
- **Sync writes:** Ingestion latency coupled to DB write time
- **Simple auth:** API keys only (no OAuth2/JWT)
- **No pre-aggregation:** On-demand queries may slow down at >1M events

All limitations have documented migration paths for production scale.

---

## 📚 Additional Documentation

- [LLM_INTERACTIONS.md](./LLM_INTERACTIONS.md) - AI-assisted development log
- [FastAPI Documentation](https://fastapi.tiangolo.com/)
- [SQLite WAL Mode](https://www.sqlite.org/wal.html)
- [Pydantic Validation](https://docs.pydantic.dev/)

---

**Built for T-Mobile Take-Home Assessment**

*Deployment-ready MVP for development/staging environments with comprehensive [production migration path](#-production-readiness-checklist) (IaC, RDS, Redis, HTTPS, CI/CD, monitoring)*
