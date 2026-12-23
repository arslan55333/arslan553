"""Database schema. Generic SQLAlchemy types only, so Postgres is a drop-in later."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Naive UTC timestamp (SQLite has no timezone support, so we store UTC everywhere)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Business(Base):
    """Master record: one row per real-world business."""

    __tablename__ = "businesses"

    id: Mapped[int] = mapped_column(primary_key=True)
    place_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    data_id: Mapped[str | None] = mapped_column(String(64), index=True)  # Google "0x..:0x.." feature id
    dedupe_key: Mapped[str | None] = mapped_column(String(255), index=True)

    name: Mapped[str] = mapped_column(String(500))
    categories: Mapped[list[str]] = mapped_column(JSON, default=list)
    phone: Mapped[str | None] = mapped_column(String(64))
    phone_norm: Mapped[str | None] = mapped_column(String(32), index=True)
    website: Mapped[str | None] = mapped_column(Text)
    domain: Mapped[str | None] = mapped_column(String(255), index=True)
    address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(255))
    state: Mapped[str | None] = mapped_column(String(8))
    zip_code: Mapped[str | None] = mapped_column(String(10), index=True)
    country: Mapped[str | None] = mapped_column(String(2), index=True)      # Phase 7: None / "US" = United States
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)

    rating: Mapped[float | None] = mapped_column(Float)
    review_count: Mapped[int | None] = mapped_column(Integer)
    hours: Mapped[Any] = mapped_column(JSON, nullable=True)
    google_maps_url: Mapped[str | None] = mapped_column(Text)
    business_status: Mapped[str | None] = mapped_column(String(64))
    claimed: Mapped[bool | None] = mapped_column(Boolean)
    # Best email (Phase 3) - quick filtering without opening the emails table
    best_email: Mapped[str | None] = mapped_column(String(320))
    email_confidence: Mapped[int | None] = mapped_column(Integer)
    email_status: Mapped[str | None] = mapped_column(String(20))      # valid | catch_all | unknown | invalid | risky
    owner_name: Mapped[str | None] = mapped_column(String(255))

    # Website score (Phase 4)
    website_score: Mapped[int | None] = mapped_column(Integer)
    website_grade: Mapped[str | None] = mapped_column(String(20))
    website_flags: Mapped[Any] = mapped_column(JSON, nullable=True)
    screenshot_path: Mapped[str | None] = mapped_column(Text)

    # Ads (Phase 5)
    ads_status: Mapped[str | None] = mapped_column(String(10))       # Active | Likely | Past | None
    lsa: Mapped[bool | None] = mapped_column(Boolean)
    ads_confidence: Mapped[int | None] = mapped_column(Integer)
    landing_score: Mapped[int | None] = mapped_column(Integer)      # 0-100, the page their ads send people to
    seo_score: Mapped[int | None] = mapped_column(Integer)          # 0-100 local SEO (on-page + Google profile)
    reputation_score: Mapped[int | None] = mapped_column(Integer)   # 0-100 reviews health (negatives, replies, speed)
    citation_score: Mapped[int | None] = mapped_column(Integer)     # 0-100 directory coverage + NAP consistency
    domain_status: Mapped[str | None] = mapped_column(String(30))   # Domain Rescue: ok | expiring_soon | expired_grace …
    spam_score: Mapped[int | None] = mapped_column(Integer)         # 0-100 "looks like a fake listing"
    profile_score: Mapped[int | None] = mapped_column(Integer)      # 0-100 Google listing completeness
    spam_reasons: Mapped[Any] = mapped_column(JSON, nullable=True)
    duplicates: Mapped[Any] = mapped_column(JSON, nullable=True)    # ids of other listings of the same business
    meta_ads: Mapped[bool | None] = mapped_column(Boolean)

    # Opportunity (Phase 6)
    opportunity_score: Mapped[int | None] = mapped_column(Integer, index=True)
    lead_label: Mapped[str | None] = mapped_column(String(10), index=True)     # Hot | Warm | Cold | Skip
    lead_reason: Mapped[str | None] = mapped_column(Text)
    scored_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Lead types by offer (Elite Phase 2): [{"key", "name", "level": hot|warm, "why"}], hot first
    offers: Mapped[Any] = mapped_column(JSON, nullable=True)
    offer_tags: Mapped[str | None] = mapped_column(String(160))     # " website:hot seo:warm " for filtering

    # Activity signals (Phase 2 Maps scraping)
    photo_count: Mapped[int | None] = mapped_column(Integer)
    last_review_at: Mapped[datetime | None] = mapped_column(DateTime)
    recent_review_dates: Mapped[Any] = mapped_column(JSON, nullable=True)  # newest reviews, ISO dates
    owner_response_rate: Mapped[float | None] = mapped_column(Float)      # share of sampled reviews answered

    # Round 6 (10x): where the owner name came from, team assignment
    owner_source: Mapped[str | None] = mapped_column(String(160))         # e.g. "Florida license board (CGC123)"
    assigned_to: Mapped[str | None] = mapped_column(String(80), index=True)  # team member username
    decision: Mapped[str | None] = mapped_column(String(10), index=True)     # Simple mode: contact | maybe | skip
    decision_reason: Mapped[str | None] = mapped_column(String(200))

    first_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    sources: Mapped[list["BusinessSource"]] = relationship(
        back_populates="business", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Business {self.id} {self.name!r} place_id={self.place_id}>"


class BusinessSource(Base):
    """Latest raw payload per provider for a business (audit trail + re-parsing)."""

    __tablename__ = "business_sources"
    __table_args__ = (Index("ix_source_provider_id", "provider", "provider_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(50))
    provider_id: Mapped[str | None] = mapped_column(String(255))
    raw: Mapped[Any] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    business: Mapped[Business] = relationship(back_populates="sources")


class Search(Base):
    """One provider query (keyword + area). Used as the search-level cache."""

    __tablename__ = "searches"
    __table_args__ = (Index("ix_search_lookup", "provider", "keyword_norm", "zip_code", "ran_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(50))
    keyword: Mapped[str] = mapped_column(String(255))
    keyword_norm: Mapped[str] = mapped_column(String(255))
    zip_code: Mapped[str | None] = mapped_column(String(10))
    location: Mapped[str | None] = mapped_column(String(255))
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    max_results: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str | None] = mapped_column(String(20), default="single")  # single | grid
    cells: Mapped[int | None] = mapped_column(Integer)
    result_count: Mapped[int] = mapped_column(Integer, default=0)
    exhausted: Mapped[bool] = mapped_column(Boolean, default=False)
    api_calls: Mapped[int] = mapped_column(Integer, default=0)
    ran_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SearchResult(Base):
    __tablename__ = "search_results"

    search_id: Mapped[int] = mapped_column(ForeignKey("searches.id", ondelete="CASCADE"), primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    rank: Mapped[int] = mapped_column(Integer)


class Enrichment(Base):
    """Timestamped result of any enrichment (emails, website score, ads ...). History is kept."""

    __tablename__ = "enrichments"
    __table_args__ = (Index("ix_enrichment_lookup", "business_id", "kind", "fetched_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(50))
    payload: Mapped[Any] = mapped_column(JSON, nullable=True)
    source: Mapped[str | None] = mapped_column(String(100))
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)


class Email(Base):
    """Emails found or guessed for a business (filled in Phase 3)."""

    __tablename__ = "emails"
    __table_args__ = (UniqueConstraint("business_id", "email"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    source: Mapped[str | None] = mapped_column(String(255))
    method: Mapped[str | None] = mapped_column(String(30))
    source_url: Mapped[str | None] = mapped_column(Text)
    is_guess: Mapped[bool] = mapped_column(Boolean, default=False)
    is_role: Mapped[bool | None] = mapped_column(Boolean)
    verification: Mapped[str | None] = mapped_column(String(50))
    confidence: Mapped[int | None] = mapped_column(Integer)
    found_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime)


class LeadStatus(Base):
    """Mini-CRM pipeline state: New -> Preview Built -> Emailed -> Replied -> Won / Lost."""

    __tablename__ = "lead_status"

    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(String(30), default="New")
    notes: Mapped[str | None] = mapped_column(Text)
    contacted_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class ApiUsage(Base):
    """One row per external API call, for the credits panel."""

    __tablename__ = "api_usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(50), index=True)
    endpoint: Mapped[str] = mapped_column(String(100))
    units: Mapped[int] = mapped_column(Integer, default=1)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class GeoCache(Base):
    """Cached geocoding results (e.g. ``zip:10001``)."""

    __tablename__ = "geo_cache"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    payload: Mapped[Any] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DomainCheck(Base):
    """Cached per-domain facts (MX records, catch-all ...) shared by all businesses."""

    __tablename__ = "domain_checks"

    domain: Mapped[str] = mapped_column(String(255), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), primary_key=True)
    payload: Mapped[Any] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SerpSnapshot(Base):
    """Cached Google results page (ads) for one keyword + location, shared by all businesses there."""

    __tablename__ = "serp_snapshots"
    __table_args__ = (Index("ix_serp_lookup", "keyword_norm", "location", "provider", "fetched_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    keyword_norm: Mapped[str] = mapped_column(String(255))
    location: Mapped[str] = mapped_column(String(255))
    provider: Mapped[str] = mapped_column(String(30))
    payload: Mapped[Any] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LeadEvent(Base):
    """History of status changes and notes (CRM timeline)."""

    __tablename__ = "lead_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    status: Mapped[str | None] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Job(Base):
    """Background work (discover runs etc.) with progress log; resumable."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    params: Mapped[Any] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|running|done|failed|cancelled
    progress: Mapped[Any] = mapped_column(JSON, nullable=True)        # list of log lines (last 300)
    done_steps: Mapped[Any] = mapped_column(JSON, nullable=True)      # e.g. ZIPs finished (for resume)
    result: Mapped[Any] = mapped_column(JSON, nullable=True)
    live: Mapped[Any] = mapped_column(JSON, nullable=True)            # rows shown while the job runs
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int | None] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime)


class Suppression(Base):
    """Do-not-contact list: unsubscribes, bounces, manual blocks. ``value`` is an email or a bare domain."""

    __tablename__ = "suppressions"

    id: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    reason: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class OutboundEmail(Base):
    """One approved email (step 0 = first email, 1.. = follow-ups). Only rows you approved ever get sent."""

    __tablename__ = "outbound_emails"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    to_email: Mapped[str] = mapped_column(String(255), index=True)
    step: Mapped[int] = mapped_column(Integer, default=0)
    angle: Mapped[str | None] = mapped_column(String(30))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    delay_days: Mapped[int | None] = mapped_column(Integer, default=0)
    # approved -> sent | failed | cancelled ; follow-ups wait as "scheduled" until step 0 is sent
    status: Mapped[str] = mapped_column(String(20), default="approved", index=True)
    approved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    message_id: Mapped[str | None] = mapped_column(String(255))
    attachment: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    mailbox: Mapped[str | None] = mapped_column(String(255))        # sending mailbox (rotation); None = default one
    in_reply_to: Mapped[str | None] = mapped_column(String(255))    # answers to a lead's reply (Reply Brain)


class GridCellCache(Base):
    """Results of one grid cell, so an interrupted ZIP scan resumes without re-running finished cells."""

    __tablename__ = "grid_cell_cache"

    key: Mapped[str] = mapped_column(String(300), primary_key=True)   # provider|keyword|cell
    records: Mapped[Any] = mapped_column(JSON, nullable=True)
    exhausted: Mapped[bool] = mapped_column(Boolean, default=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class AdSweep(Base):
    """One ads-first run: which businesses advertised for which searches, where (for 'new advertiser' alerts)."""

    __tablename__ = "ad_sweeps"

    id: Mapped[int] = mapped_column(primary_key=True)
    keyword: Mapped[str] = mapped_column(String(200), index=True)
    locations: Mapped[Any] = mapped_column(JSON, nullable=True)      # ["New York, NY", ...]
    queries: Mapped[Any] = mapped_column(JSON, nullable=True)        # search phrases used
    searches: Mapped[int | None] = mapped_column(Integer, default=0)
    failed: Mapped[int | None] = mapped_column(Integer, default=0)
    advertisers: Mapped[Any] = mapped_column(JSON, nullable=True)    # [{business_id, name, domain, kinds, hits, new}]
    watch_id: Mapped[int | None] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Watch(Base):
    """A saved keyword + places to re-check every week for new advertisers."""

    __tablename__ = "watches"

    id: Mapped[int] = mapped_column(primary_key=True)
    keyword: Mapped[str] = mapped_column(String(200))
    locations: Mapped[Any] = mapped_column(JSON, nullable=True)
    kind: Mapped[str | None] = mapped_column(String(20), default="ads")         # ads (new advertisers) | rank
    business_id: Mapped[int | None] = mapped_column(Integer)                   # rank watches: whose rank map
    variations: Mapped[int | None] = mapped_column(Integer, default=4)
    every_days: Mapped[int | None] = mapped_column(Integer, default=7)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Alert(Base):
    """Something worth your attention, e.g. a business that started advertising this week."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), default="new_advertiser")
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    watch_id: Mapped[int | None] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(Text)
    seen: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class RankGrid(Base):
    """One geo-grid rank run: Google Maps results searched from every point of an N×N grid."""

    __tablename__ = "rank_grids"

    id: Mapped[int] = mapped_column(primary_key=True)
    keyword: Mapped[str] = mapped_column(String(200), index=True)
    label: Mapped[str | None] = mapped_column(String(200))
    center_lat: Mapped[float] = mapped_column(Float)
    center_lng: Mapped[float] = mapped_column(Float)
    size: Mapped[int] = mapped_column(Integer, default=7)
    spacing_km: Mapped[float] = mapped_column(Float, default=1.0)
    zoom: Mapped[int | None] = mapped_column(Integer)
    focus_business_id: Mapped[int | None] = mapped_column(Integer)
    points: Mapped[Any] = mapped_column(JSON, nullable=True)     # [{r, c, lat, lng, ranks: [business ids], error}]
    summary: Mapped[Any] = mapped_column(JSON, nullable=True)    # leaderboard (see geo.rankgrid.summarize)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class CitationSource(Base):
    """Citation Bank (Elite Phase 5): a site where local businesses get listed. Area / niche are "" for national
    directories (Yelp, BBB …), else e.g. "Katy, TX" / "plumber" for local sources."""

    __tablename__ = "citation_sources"
    __table_args__ = (UniqueConstraint("domain", "area", "niche"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    domain: Mapped[str] = mapped_column(String(255), index=True)
    area: Mapped[str] = mapped_column(String(120), default="", index=True)
    niche: Mapped[str] = mapped_column(String(80), default="", index=True)
    label: Mapped[str | None] = mapped_column(String(160))
    kind: Mapped[str | None] = mapped_column(String(30), index=True)   # directory | social | chamber | best_list ...
    core: Mapped[bool] = mapped_column(Boolean, default=False)
    example_url: Mapped[str | None] = mapped_column(Text)
    submit_url: Mapped[str | None] = mapped_column(Text)
    businesses: Mapped[int] = mapped_column(Integer, default=0)      # distinct businesses seen listed there
    competitors: Mapped[int] = mapped_column(Integer, default=0)     # ... of them competitors (from gap checks)
    seen_ids: Mapped[Any] = mapped_column(JSON, nullable=True)
    competitor_ids: Mapped[Any] = mapped_column(JSON, nullable=True)
    indexed: Mapped[bool | None] = mapped_column(Boolean)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime, index=True)


class CitationTask(Base):
    """Citation Builder: one place where one client should be listed, and how far it is."""

    __tablename__ = "citation_tasks"
    __table_args__ = (UniqueConstraint("business_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(Integer, index=True)
    key: Mapped[str] = mapped_column(String(120))                 # directory key ("yelp") or "web:<domain>" from the Citation Bank
    name: Mapped[str] = mapped_column(String(160))
    domain: Mapped[str | None] = mapped_column(String(255))
    kind: Mapped[str | None] = mapped_column(String(20))          # map | general | trade | social | data | best | local
    tier: Mapped[int] = mapped_column(Integer, default=3)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    reason: Mapped[str | None] = mapped_column(Text)              # why it is on the list, with the number behind it
    add_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="todo", index=True)      # todo | sent | live | fix | skip
    before: Mapped[str | None] = mapped_column(String(10))        # what the first check found: live | fix | none
    listing_url: Mapped[str | None] = mapped_column(Text)
    issues: Mapped[Any] = mapped_column(JSON, nullable=True)      # what is wrong on the listing
    shown: Mapped[Any] = mapped_column(JSON, nullable=True)       # {"phone", "address", "title"} as the listing shows them
    login: Mapped[str | None] = mapped_column(String(200))        # the email the account was made with (never a password)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    live_at: Mapped[datetime | None] = mapped_column(DateTime)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    result: Mapped[str | None] = mapped_column(String(200))       # one line about the last look


class RankMatrix(Base):
    """Elite Phase 3: Google Maps searched for a few keywords from a few places around one lead."""

    __tablename__ = "rank_matrices"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(Integer, index=True)
    keywords: Mapped[Any] = mapped_column(JSON, nullable=True)     # ["plumber", "emergency plumber", ...]
    places: Mapped[Any] = mapped_column(JSON, nullable=True)       # [{name, text, lat, lng, kind}]
    cells: Mapped[Any] = mapped_column(JSON, nullable=True)        # [{kw, place, ranks: [business ids], error}]
    summary: Mapped[Any] = mapped_column(JSON, nullable=True)      # see geo.rankmatrix.analyse
    zoom: Mapped[int | None] = mapped_column(Integer)
    label: Mapped[str | None] = mapped_column(String(10))           # Phase 7: "night" = searched at local evening
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Registration(Base):
    """A newly registered company from a state's open business registry (new-business radar)."""

    __tablename__ = "registrations"
    __table_args__ = (UniqueConstraint("state", "reg_id", name="uq_registration"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    state: Mapped[str] = mapped_column(String(2), index=True)
    reg_id: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(255))
    filed: Mapped[str | None] = mapped_column(String(10), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(80))
    city: Mapped[str | None] = mapped_column(String(120))
    zip_code: Mapped[str | None] = mapped_column(String(10))
    county: Mapped[str | None] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(String(255))
    contact: Mapped[str | None] = mapped_column(String(255))
    keyword: Mapped[str | None] = mapped_column(String(200), index=True)
    found: Mapped[Any] = mapped_column(JSON, nullable=True)          # web search: website, phones, listings
    business_id: Mapped[int | None] = mapped_column(Integer)        # once added to leads
    seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# ── Round 6 (10x) ──────────────────────────────────────────────────────
class InboundReply(Base):
    """A message a lead sent back, with what it means (Reply Brain). One row per received message."""

    __tablename__ = "inbound_replies"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    mailbox: Mapped[str | None] = mapped_column(String(255))
    from_email: Mapped[str | None] = mapped_column(String(255), index=True)
    subject: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str | None] = mapped_column(Text)                  # only the new part (quoted text removed)
    # interested | question | later | not_interested | unsubscribe | wrong_person | auto_reply | bounce | other
    category: Mapped[str] = mapped_column(String(20), index=True)
    matched_by: Mapped[str | None] = mapped_column(String(20))      # thread | address | domain | subject
    reason: Mapped[str | None] = mapped_column(String(255))
    handled: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Signal(Base):
    """A trigger worth acting on now (started ads, broken landing page, domain expiring ...)."""

    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), unique=True, index=True)   # dedupe: kind|business|detail
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(300))
    detail: Mapped[str | None] = mapped_column(Text)
    angle: Mapped[str | None] = mapped_column(Text)                 # one email sentence for this trigger
    priority: Mapped[int] = mapped_column(Integer, default=50)      # 0-100, higher = act first
    seen: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class PageView(Base):
    """Someone opened a preview / audit page / video (view tracking)."""

    __tablename__ = "page_views"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(200), index=True)
    business_id: Mapped[int | None] = mapped_column(Integer, index=True)
    kind: Mapped[str | None] = mapped_column(String(20))            # preview | audit | video
    visitor: Mapped[str | None] = mapped_column(String(64))         # hashed ip + user agent (no personal data kept)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class LicenseRecord(Base):
    """One row from a state license board file (owner / qualifier names for Owner Finder)."""

    __tablename__ = "license_records"
    __table_args__ = (UniqueConstraint("source", "license_no", name="uq_license"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(40), index=True)     # fl_dbpr | generic | ...
    license_no: Mapped[str] = mapped_column(String(60))
    person_name: Mapped[str | None] = mapped_column(String(255))
    business_name: Mapped[str | None] = mapped_column(String(255))
    name_key: Mapped[str | None] = mapped_column(String(255), index=True)  # normalised business name
    address: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str | None] = mapped_column(String(2))
    zip_code: Mapped[str | None] = mapped_column(String(10), index=True)
    phone: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str | None] = mapped_column(String(40))
    license_type: Mapped[str | None] = mapped_column(String(80))
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class KeywordMetric(Base):
    """Search volume and cost per click for a keyword in a place (Keyword Planner export or DataForSEO)."""

    __tablename__ = "keyword_metrics"
    __table_args__ = (UniqueConstraint("keyword", "location", "source", name="uq_keyword_metric"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    keyword: Mapped[str] = mapped_column(String(200), index=True)
    location: Mapped[str] = mapped_column(String(120), default="US")
    volume: Mapped[int | None] = mapped_column(Integer)
    cpc_low: Mapped[float | None] = mapped_column(Float)
    cpc_high: Mapped[float | None] = mapped_column(Float)
    competition: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(30), default="keyword_planner")
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AdObservation(Base):
    """One live check of whether a business's ad showed (for 'seen in 5 of 6 checks')."""

    __tablename__ = "ad_observations"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    keyword: Mapped[str | None] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(120))
    seen: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str | None] = mapped_column(String(30))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class User(Base):
    """Team mode: a person who can log in to the dashboard."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="member")    # admin | member
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CallLog(Base):
    """One phone call to a lead and how it went (team call list)."""

    __tablename__ = "call_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    username: Mapped[str | None] = mapped_column(String(80))
    # no_answer | voicemail | talked | interested | not_interested | callback | wrong_number
    outcome: Mapped[str] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    callback_at: Mapped[datetime | None] = mapped_column(DateTime)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

