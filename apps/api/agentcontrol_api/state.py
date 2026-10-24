from __future__ import annotations

from dataclasses import dataclass, field

from .analytics.sinks import DirectBus, EventBus, PostgresSink, PubSubBus
from .analytics.store import AnalyticsStore, BigQueryAnalyticsStore, PostgresAnalyticsStore
from .config import Settings
from .db import Database
from .security.identity import IdentityVerifier, build_verifier
from .security.keycache import KeyCache
from .security.ratelimit import TokenBucketLimiter


@dataclass
class AppState:
    settings: Settings
    db: Database
    verifier: IdentityVerifier
    bus: EventBus
    store: AnalyticsStore
    key_cache: KeyCache
    limiter: TokenBucketLimiter
    auth_fail_limiter: TokenBucketLimiter
    handoffs_seen: set[tuple[str, str, str]] = field(default_factory=set)


def build_state(settings: Settings, *, bus: EventBus | None = None, store: AnalyticsStore | None = None,
                verifier: IdentityVerifier | None = None) -> AppState:
    db = Database(settings)
    if bus is None:
        bus = PubSubBus(settings.pubsub_topic or "") if settings.event_bus == "pubsub" else DirectBus(
            PostgresSink(db.sessionmaker))
    if store is None:
        if settings.analytics_backend == "bigquery":
            store = BigQueryAnalyticsStore(settings.gcp_project_id or "", settings.bq_dataset, settings.bq_table,
                                           settings.bq_location, settings.bq_max_bytes_billed)
        else:
            store = PostgresAnalyticsStore(db.sessionmaker)
    return AppState(
        settings=settings, db=db, verifier=verifier or build_verifier(settings), bus=bus, store=store,
        key_cache=KeyCache(settings.key_cache_ttl_s),
        limiter=TokenBucketLimiter(settings.sdk_rate_limit_per_s, settings.sdk_rate_limit_burst),
        auth_fail_limiter=TokenBucketLimiter(1.0, 20),
    )
