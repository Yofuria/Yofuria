"""Build paper-level time series and match citing works within each publication."""

from collections import defaultdict
from datetime import datetime, timedelta
import json
import time
import unicodedata
from urllib.error import HTTPError


def normalize(title):
    text = unicodedata.normalize("NFKC", title).casefold()
    return "".join(ch for ch in text if ch.isalnum())


def keys(work):
    identities = {("title", normalize(work["title"]))}
    for field in ("doi", "arxiv"):
        if work.get(field):
            value = work[field].strip().lower()
            if value.startswith("10.48550/arxiv."):
                identities.add(("arxiv", value.split("arxiv.")[1]))
            else:
                identities.add((field, value))
    return identities


def union_count(works):
    # One work can bridge a title-only record and another version with a DOI.
    clusters = []
    for work in works:
        group = keys(work)
        separate = []
        for known in clusters:
            if group.isdisjoint(known):
                separate.append(known)
            else:
                group.update(known)
        clusters = separate + [group]
    return len(clusters)


def semantic_works(paper_id, fetch):
    works = {}
    offset = 0
    while True:
        url = (f"https://api.semanticscholar.org/graph/v1/paper/{paper_id}/citations"
               f"?fields=title,externalIds&limit=1000&offset={offset}")
        for attempt in range(3):
            try:
                page = fetch(url)
                break
            except HTTPError as exc:
                if attempt == 2 or exc.code not in (429, 502, 503, 504):
                    raise
                time.sleep(3 * (attempt + 1))
        if page["offset"] != offset:
            raise ValueError("Unexpected citing-paper page")
        for record in page["data"]:
            item = record.get("citingPaper") or {}
            if not item.get("paperId") or not item.get("title"):
                continue
            external = item.get("externalIds") or {}
            work = {"title": item["title"]}
            if external.get("ArXiv"):
                work["arxiv"] = external["ArXiv"]
            if external.get("DOI"):
                work["doi"] = external["DOI"]
            works[item["paperId"]] = work
        if page.get("next") is None:
            return list(works.values())
        if page["next"] <= offset or not page["data"]:
            raise ValueError("Non-advancing citation cursor")
        offset = page["next"]


def refresh_semantic(papers, cache, fetch, now):
    threshold = datetime.fromisoformat(now.replace("Z", "+00:00")) - timedelta(days=14)
    for paper in papers:
        pid, count = paper["id"], paper["count"]
        if count == 0:
            paper["works"] = []
            continue
        old = cache.get(pid, {})
        if old.get("count") == count:
            paper["works"] = old["works"]
            if datetime.fromisoformat(old["at"].replace("Z", "+00:00")) > threshold:
                continue
        try:
            time.sleep(1.1)
            works = semantic_works(pid, fetch)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            print(f"::warning::Citing list unavailable for {pid} ({type(error).__name__}).")
            continue
        if len(works) < len(paper.get("works", [])):
            continue
        paper["works"] = works
        if len(works) >= count:
            cache[pid] = {"at": now, "count": count, "works": works}


def google_papers(scholar):
    papers = []
    for pid, item in scholar.get("publications", {}).items():
        works = item.get("citingWorks", {}).get("works", [])
        papers.append({"id": pid, "title": item["bib"]["title"], "count": item["num_citations"],
                       "works": works})
    return papers


def paper_counts(catalog, details):
    # Prefer stable IDs, using a title match for new versions or across providers.
    by_title = {normalize(p["title"]): key for key, p in catalog.items()}
    by_id = {pid: key for key, p in catalog.items() for pid in p["ids"]}
    grouped = defaultdict(lambda: defaultdict(list))
    for source, rows in details.items():
        for row in rows:
            pid = row["id"]
            title = row["title"].strip()
            key = by_id.get(pid) or by_title.get(normalize(title)) or pid
            entry = catalog.setdefault(key, {"title": title, "ids": []})
            if pid not in entry["ids"]:
                entry["ids"].append(pid)
            if row.get("arxiv"):
                entry.update(title=title, arxiv=row["arxiv"])
            by_title[normalize(title)] = by_id[pid] = key
            grouped[key][source].append(row)

    counts = {name: {} for name in details}
    combined = {}
    incomplete = []
    for key, sources in grouped.items():
        for source, rows in sources.items():
            counts[source][key] = sum(row["count"] for row in rows)
        if len(details) < 2:
            continue
        cited = [row for rows in sources.values() for row in rows if row["count"]]
        if len(cited) <= 1:
            combined[key] = cited[0]["count"] if cited else 0
            continue
        works = [work for row in cited for work in row.get("works", [])]
        if any(len(row.get("works", [])) < row["count"] for row in cited):
            incomplete.append(key)
            # Missing identities may overlap across sources. Count only observed
            # matches, with the largest single record as a conservative floor.
            combined[key] = max(union_count(works), max(row["count"] for row in cited))
        else:
            combined[key] = union_count(works)
    if combined:
        counts["combined"] = combined
    return counts, incomplete


def record(history, citations, now, details):
    point = {"at": now}
    for name, source in citations.get("sources", {}).items():
        if name in ("googleScholar", "semanticScholar"):
            point[name] = source["value"]
    if not citations.get("sources"):
        point["googleScholar"] = citations["value"]
    if details:
        counts, partial = paper_counts(history["papers"], details)
        point["counts"] = counts
        if "combined" in counts:
            point["combined"] = sum(counts["combined"].values())
            point["partial"] = partial
    series = history["history"]
    if series and series[-1]["at"] == now:
        series[-1] = point
    elif not series or series[-1]["at"] < now:
        series.append(point)


def update_history(output, stats, details, fetch):
    path = output / "citation-history.json"
    cache_path = output / "citing-works.json"
    history = json.loads(path.read_text()) if path.exists() else {"version": 1, "papers": {}, "history": []}
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    now = stats["generatedAt"]
    citations = stats["citations"]
    valid = {}
    for name, rows in details.items():
        if (rows and all(isinstance(p["title"], str) and normalize(p["title"])
                         and type(p["count"]) is int and p["count"] >= 0 for p in rows)
                and sum(p["count"] for p in rows) == citations["sources"][name]["value"]):
            valid[name] = rows
        else:
            print(f"::warning::Missing or incomplete paper breakdown for {name}.")
    if "semanticScholar" in valid:
        refresh_semantic(valid["semanticScholar"], cache, fetch, now)
    record(history, citations, now, valid)
    history["updated"] = {name: row["updatedAt"] for name, row in citations["sources"].items()}
    for dest, data in ((path, history), (cache_path, cache)):
        temp = dest.with_suffix(".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
        temp.replace(dest)
