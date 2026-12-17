"""News intelligence: ingest -> link to tracked companies -> de-duplicate -> embed -> cluster -> classify."""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.agents.news import classify
from app.db.models import Company, CorporateEvent, NewsCluster, NewsItem
from app.db.session import inserted, session_scope
from app.llm.client import LLMClient, LLMSetupError
from app.monitoring.tracked import tracked_symbols
from app.providers import news as feeds
from app.providers.names import build_matcher, context_rejects, short_name
from app.services.settings_store import get_section

log = logging.getLogger(__name__)


def _h(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", "ignore")).hexdigest()


def title_key(title: str) -> str:
    return _h(re.sub(r"[^a-z0-9 ]", "", title.lower()).strip())


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def ingest(db: Session) -> dict:
    """Fetch feeds and store new items linked to tracked companies. Returns counts."""
    tracked = tracked_symbols(db)
    if not tracked:
        return {"tracked": 0, "new": 0}
    companies = {c.symbol: c for c in db.scalars(select(Company).where(Company.symbol.in_(tracked)))}
    matcher = build_matcher({s: c.aliases or [short_name(c.name)] for s, c in companies.items()})
    lookback = get_section(db, "monitoring")["news_lookback_days"]
    candidates: list[dict] = []

    for s, c in companies.items():
        for it in feeds.google_news(f'"{short_name(c.name)}"', min(lookback, 7)):
            text = it["title"] + " " + (it.get("summary") or "")
            # A search hit for "ITC" can be a GST input-tax-credit story: apply the same context rules as the matcher.
            own = [] if context_rejects(s, text) else [s]
            it["symbols"] = sorted(set(own + matcher(it["title"])))
            if it["symbols"]:
                candidates.append(it)
    for it in feeds.general_news():
        syms = matcher(it["title"] + " " + (it.get("summary") or ""))
        if syms:
            it["symbols"] = syms
            candidates.append(it)
    for it in feeds.regulatory_news():
        it["symbols"] = matcher(it["title"] + " " + (it.get("summary") or ""))
        candidates.append(it)  # regulator releases are kept even when no company is named

    # Exchange filings for tracked companies become 'exchange' items so they cluster with related news.
    since = datetime.now(timezone.utc) - timedelta(days=lookback)
    for e in db.scalars(select(CorporateEvent).where(CorporateEvent.symbol.in_(tracked),
                                                     CorporateEvent.published_at >= since)):
        candidates.append({"url": e.url or f"nse:{e.dedupe_key}", "title": e.title, "summary": (e.description or "")[:1000],
                           "publisher": "NSE filing", "published_at": e.published_at.isoformat() if e.published_at else None,
                           "feed": f"nse_{e.event_type}", "origin": "exchange", "symbols": [e.symbol]})

    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback)
    recent_titles = {t for (t,) in db.execute(select(NewsItem.title_hash).where(NewsItem.fetched_at >= cutoff))}
    new = 0
    for it in candidates:
        pub = _dt(it.get("published_at"))
        if pub and pub < cutoff:
            continue
        tk = title_key(it["title"])
        if tk in recent_titles:
            continue
        stmt = pg_insert(NewsItem).values(
            url_hash=_h(it["url"]), title_hash=tk, url=it["url"], title=it["title"][:2000], summary=it.get("summary"),
            publisher=(it.get("publisher") or "")[:128] or None, feed=it["feed"][:64], origin=it["origin"],
            published_at=pub, symbols=it.get("symbols", []),
        ).on_conflict_do_nothing(index_elements=["url_hash"])
        if inserted(db, stmt):
            new += 1
            recent_titles.add(tk)
    db.commit()
    return {"tracked": len(tracked), "candidates": len(candidates), "new": new}


CLUSTER_LOCK = 7_340_001  # pg advisory lock id for news clustering


def _cos(a: np.ndarray, b: np.ndarray) -> float:
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


# Words that carry no event identity in Indian market headlines.
_STOP = set("""a an the and or of to in on for with by from at as is are was were be been it its this that these those
into over after before than about up down new news says said report reports via amid how why what who will would can
could may might not no more most less top under vs ltd limited inc co company share shares stock stocks price today
live update updates india indian market markets nse bse sensex nifty rs crore cr lakh per cent percent q1 q2 q3 q4 fy
fy26 fy27 fy28 quarter quarterly year years day week month results result""".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9&'-]{2,}", text.lower()) if w not in _STOP}


def _lexical(a: set[str], b: set[str], idf: dict[str, float]) -> float:
    """IDF-weighted overlap of distinctive words (0..1): 'Titan', 'Rakesh Singh', 'Vascon' identify an event."""
    inter = a & b
    if not inter:
        return 0.0
    w = lambda ws: sum(idf.get(x, 0.0) for x in ws)  # noqa: E731
    return w(inter) / max(1e-9, min(w(a), w(b)))


def cluster_new(db: Session, client: LLMClient | None = None) -> int:
    """Embed unclustered items and attach each to a recent cluster about the same event, or start one.

    Headline embeddings alone cannot separate "same event" from "same company, different story" (measured on live
    data: same-event pairs median cosine 0.73, unrelated same-company pairs reach 0.76), so a match needs either a
    very high cosine, or a moderate cosine plus shared distinctive words. Matching is single-link against members.
    """
    # Stages can overlap (e.g. pre-market and news both ingest): one clusterer at a time, or two processes assign
    # the same items. The lock is transaction-scoped and released by the commit at the end.
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": CLUSTER_LOCK})
    items = db.scalars(select(NewsItem).where(NewsItem.cluster_id.is_(None)).order_by(NewsItem.published_at)
                       .limit(400).execution_options(populate_existing=True)).all()
    if not items:
        db.commit()
        return 0
    cfg = get_section(db, "monitoring")
    strong = float(cfg.get("cluster_similarity", 0.82))
    soft = float(cfg.get("cluster_min_similarity", 0.55))
    min_lex = float(cfg.get("cluster_word_overlap", 0.35))
    client = client or LLMClient(log_runs=False)
    try:
        vecs = []
        for i in range(0, len(items), 32):
            vecs += client.embed([f"{it.title}. {(it.summary or '')[:300]}" for it in items[i:i + 32]])
    except Exception as e:
        log.warning("embedding failed, clustering by title only: %s", e)
        vecs = [None] * len(items)

    since = datetime.now(timezone.utc) - timedelta(days=4)
    clusters = db.scalars(select(NewsCluster).where(NewsCluster.last_seen >= since)).all()
    by_id = {c.id: c for c in clusters}
    members: dict[int, list[tuple[np.ndarray, set[str]]]] = {c.id: [] for c in clusters}
    corpus = [it.title for it in items]
    if by_id:
        for m in db.scalars(select(NewsItem).where(NewsItem.cluster_id.in_(list(by_id)), NewsItem.embedding.isnot(None))):
            if m.cluster_id in members:
                members[m.cluster_id].append((np.array(m.embedding), _words(m.title)))
            corpus.append(m.title)
    df: dict[str, int] = {}
    for t in corpus:
        for w in _words(t):
            df[w] = df.get(w, 0) + 1
    idf = {w: float(np.log((len(corpus) + 1) / (c + 1))) for w, c in df.items()}
    # the company's own name is in every headline about it: it says nothing about which event
    own: dict[str, set[str]] = {}
    syms = {s for it in items for s in (it.symbols or [])} | {s for c in clusters for s in (c.symbols or [])}
    for co in db.scalars(select(Company).where(Company.symbol.in_(syms))) if syms else []:
        own[co.symbol] = _words(co.name) | {co.symbol.lower()} | {w for a in (co.aliases or []) for w in _words(a)}

    made = 0
    for it, v in zip(items, vecs):
        vec = np.array(v) if v is not None else None
        it.embedding = v
        words = _words(it.title)
        best, best_sim = None, 0.0
        if vec is not None:
            for cid, mem in members.items():
                c = by_id[cid]
                shared = set(c.symbols or []) & set(it.symbols or [])
                if not (shared or (not c.symbols and not it.symbols)) or not mem:
                    continue
                drop = set().union(*(own.get(s, set()) for s in shared)) if shared else set()
                sim = max(_cos(vec, mv) for mv, _ in mem)
                if sim < soft:
                    continue
                lex = max(_lexical(words - drop, mw - drop, idf) for _, mw in mem)
                if (sim >= strong or lex >= min_lex) and sim > best_sim:
                    best, best_sim = c, sim
        when = it.published_at or it.fetched_at
        if best is not None:
            it.cluster_id = best.id
            mem = members[best.id]
            best.centroid = list((np.array(best.centroid) * len(mem) + vec) / (len(mem) + 1)) if best.centroid is not None else v
            mem.append((vec, words))
            best.last_seen = max(best.last_seen, when)
            best.symbols = sorted(set(best.symbols or []) | set(it.symbols or []))
            if it.origin in ("exchange", "regulator") and best.verification:
                best.verification = "verified"
        else:
            c = NewsCluster(title=it.title, first_seen=when, last_seen=when, symbols=it.symbols or [], centroid=v)
            if it.origin == "regulator" and not it.symbols:
                # Regulator releases with no tracked company: store unclassified, informational.
                c.category, c.severity, c.verification = "government_policy", "informational", "verified"
                c.summary, c.classified_at = it.title, datetime.now(timezone.utc)
            db.add(c)
            db.flush()
            it.cluster_id = c.id
            by_id[c.id] = c
            members[c.id] = [(vec, words)] if vec is not None else []
            made += 1
    db.commit()
    return made


def classify_pending(limit: int = 60) -> int:
    """Classify unclassified clusters (LLM queue). Returns number classified."""
    client = LLMClient()
    done = 0
    with session_scope() as db:
        since = datetime.now(timezone.utc) - timedelta(days=4)
        clusters = db.scalars(select(NewsCluster).where(NewsCluster.classified_at.is_(None), NewsCluster.last_seen >= since)
                              .order_by(NewsCluster.last_seen.desc()).limit(limit)).all()
        if not clusters:
            return 0
        names = {c.symbol: short_name(c.name) for c in db.scalars(select(Company).where(
            Company.symbol.in_({s for cl in clusters for s in cl.symbols or []})))}
        payload = []
        for cl in clusters:
            items = db.scalars(select(NewsItem).where(NewsItem.cluster_id == cl.id).limit(4)).all()
            origin = "exchange" if any(i.origin == "exchange" for i in items) else (
                "regulator" if any(i.origin == "regulator" for i in items) else "news")
            payload.append({
                "cluster": cl, "title": cl.title + (f" [also: {'; '.join(i.title for i in items[1:3])}]" if len(items) > 1 else ""),
                "summary": " ".join((i.summary or "")[:250] for i in items[:2]),
                "publisher": ", ".join(sorted({i.publisher or "" for i in items}))[:120],
                "published_at": cl.last_seen.isoformat(), "origin": origin,
                "about": ", ".join(f"{names.get(s, s)} ({s})" for s in cl.symbols or []) or "Indian markets",
            })
        for i in range(0, len(payload), 10):
            batch = payload[i:i + 10]
            subject = "; ".join(sorted({p["about"] for p in batch}))
            try:
                res = classify(client, [{k: v for k, v in p.items() if k != "cluster"} | {"title": f"[{p['about']}] {p['title']}"}
                                        for p in batch], subject)
            except LLMSetupError as e:
                log.warning("news classification stopped: %s", e)
                break
            except Exception as e:
                log.warning("classification batch failed: %s", e)
                continue
            for p, r in zip(batch, res):
                cl = p["cluster"]
                if not r.get("relevant", True):
                    cl.category, cl.severity = "irrelevant", None
                else:
                    cl.category, cl.severity = r.get("category"), r.get("severity")
                cl.verification = r.get("verification")
                cl.summary, cl.why_it_matters = r.get("summary"), r.get("why_it_matters")
                cl.classified_at = datetime.now(timezone.utc)
                done += 1
            db.commit()
    return done
