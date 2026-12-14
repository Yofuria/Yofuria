"""Generate shared homepage metrics and small SVG badges, using only the stdlib.

Compare Google Scholar's cache with Semantic Scholar's per-paper citation sum.
Display the larger citation count and link the badge to its author profile.
Stars count the listed projects, including organization repositories, once each.
On a failed request, retain that source's last successful value and timestamp.
"""

import json
import os
import sys
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from citation_history import google_papers, update_history

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "metrics"


def fetch_json(url):
    headers = {"User-Agent": "Yofuria-profile-metrics", "Accept": "application/json"}
    if url.startswith("https://api.github.com/"):
        headers["X-GitHub-Api-Version"] = "2022-11-28"
        if token := os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = f"Bearer {token}"
    with urlopen(Request(url, headers=headers), timeout=25) as response:
        return json.load(response)


def count(value):
    if type(value) is not int or not 0 <= value <= 2**53 - 1:
        raise ValueError("Expected a non-negative integer count")
    return value


def utc_date(value):
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    # The existing Scholar crawler writes its UTC runner time without an offset.
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return date.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def semantic_citations(author_id, details=None):
    base = f"https://api.semanticscholar.org/graph/v1/author/{author_id}"
    paper_fields = "citationCount" if details is None else "citationCount,title,externalIds"
    fields = ",".join("papers." + field for field in paper_fields.split(","))
    author = fetch_json(base + "?fields=authorId,name,paperCount,citationCount," + fields)
    if not isinstance(author, dict) or author.get("authorId") != author_id:
        raise ValueError("Semantic Scholar author does not match the configured ID")
    expected = count(author["paperCount"])
    papers = {}

    def add_papers(rows):
        if not isinstance(rows, list):
            raise ValueError("Invalid Semantic Scholar paper list")
        for paper in rows:
            if not isinstance(paper, dict):
                raise ValueError("Invalid Semantic Scholar paper")
            paper_id = paper["paperId"]
            if not isinstance(paper_id, str) or not paper_id:
                raise ValueError("Missing Semantic Scholar paper ID")
            citations = count(paper["citationCount"])
            if paper_id in papers and papers[paper_id]["count"] != citations:
                raise ValueError("Conflicting citation counts for a duplicate paper")
            papers[paper_id] = {"id": paper_id, "title": paper.get("title"), "count": citations,
                                "arxiv": (paper.get("externalIds") or {}).get("ArXiv")}

    add_papers(author["papers"])
    if len(papers) < expected:
        # Embedded author papers can be truncated. Retrieve the full paginated list.
        papers.clear()
        offset = 0
        while True:
            page = fetch_json(base + f"/papers?fields={paper_fields}&limit=1000&offset={offset}")
            if not isinstance(page, dict) or page.get("offset") != offset:
                raise ValueError("Unexpected Semantic Scholar pagination offset")
            add_papers(page["data"])
            if page.get("next") is None:
                break
            next_offset = count(page["next"])
            if next_offset <= offset or next_offset > expected:
                raise ValueError("Invalid Semantic Scholar pagination cursor")
            offset = next_offset

    if len(papers) != expected:
        raise ValueError("Incomplete Semantic Scholar paper list; keeping the previous snapshot")
    total = count(sum(row["count"] for row in papers.values()))
    # The author aggregate can differ from the website. On 2026-11-15 it was
    # 103, while these 10 paper counts summed to the website's displayed 107.
    print(f"Semantic Scholar: {total} citations across {len(papers)} papers "
          f"(author aggregate: {count(author['citationCount'])}).")
    if details is not None:
        details["semanticScholar"] = list(papers.values())
    return total


def use_browser_snapshot(snapshot, config, sources, details, now):
    """Use only newer, single-source CiteBeat uploads for the configured author."""
    if snapshot.get("schema") != "citation.snapshot" or snapshot.get("schemaVersion") != 1:
        raise ValueError("Unknown snapshot format")
    source = snapshot["source"]
    if source["provider"] == "scholar" and source["authorId"] == config["scholarId"]:
        name = "googleScholar"
        url = f"https://scholar.google.com/citations?user={config['scholarId']}"
    elif source["provider"] == "semanticscholar" and str(source["authorId"]) == config["semanticScholarId"]:
        name = "semanticScholar"
        url = config["semanticScholarUrl"]
    else:
        raise ValueError("Wrong author or unsupported provider")
    at = utc_date(source["fetchedAt"])
    if at > now or at <= sources.get(name, {}).get("updatedAt", ""):
        return
    total = count(snapshot["metrics"]["citations"])
    rows = [{"id": p["id"], "title": p["title"], "count": count(p["citations"])}
            for p in snapshot["papers"]]
    if (not rows or len(rows) != count(snapshot["metrics"]["paperCount"])
            or len({p["id"] for p in rows}) != len(rows) or sum(p["count"] for p in rows) != total
            or not all(isinstance(p["id"], str) and p["id"] and isinstance(p["title"], str)
                       and p["title"].strip() for p in rows)):
        raise ValueError("Incomplete snapshot")
    if details is not None:
        existing = {p["title"].casefold(): p for p in details.get(name, []) if p.get("title")}
        for i, row in enumerate(rows):
            old = existing.get(row["title"].casefold())
            if old and old["count"] == row["count"]:
                rows[i] = old
        details[name] = rows
    sources[name] = {"value": total, "updatedAt": at, "url": url}


def collect_citations(config, previous, now, details=None):
    old_citations = previous.get("citations", {})
    cached = dict(old_citations.get("sources", {}))
    # Migrate the original Google-only JSON without losing its last good value.
    if not cached and old_citations.get("url", "").startswith("https://scholar.google.com/"):
        cached["googleScholar"] = {k: old_citations[k] for k in ("value", "updatedAt", "url")}
    sources = {}
    try:
        scholar = fetch_json(config["scholarDataUrl"])
        if scholar.get("scholar_id") != config["scholarId"]:
            raise ValueError("Scholar profile does not match the configured ID")
        sources["googleScholar"] = {
            "value": count(scholar["citedby"]),
            "updatedAt": utc_date(scholar["updated"]),
            "url": f"https://scholar.google.com/citations?user={config['scholarId']}",
        }
        if details is not None:
            try:
                details["googleScholar"] = google_papers(scholar)
            except (AttributeError, TypeError, KeyError):
                print("::warning::Incomplete Google Scholar paper list.")
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        if "googleScholar" in cached:
            sources["googleScholar"] = cached["googleScholar"]
        print("Google Scholar unavailable; retaining its last valid snapshot if available.", file=sys.stderr)

    try:
        sources["semanticScholar"] = {
            "value": semantic_citations(config["semanticScholarId"], details),
            "updatedAt": now,
            "url": config["semanticScholarUrl"],
        }
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        if "semanticScholar" in cached:
            sources["semanticScholar"] = cached["semanticScholar"]
        print("Semantic Scholar unavailable; retaining its last valid snapshot if available.", file=sys.stderr)

    upload = OUTPUT / "citebeat.json"
    if details is not None and upload.is_file():
        try:
            use_browser_snapshot(json.loads(upload.read_text()), config, sources, details, now)
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            print("::warning::Ignoring invalid CiteBeat upload.")
    if not sources:
        raise RuntimeError("No valid citation counts available; leaving all published output untouched")
    for source in sources.values():
        count(source["value"])
        utc_date(source["updatedAt"])
    # Ties prefer Google Scholar. Compare the current snapshots, not past maxima:
    # fresh counts can decrease after profile corrections.
    winner = max(sources, key=lambda key: (sources[key]["value"], key == "googleScholar"))
    return {**sources[winner], "sources": sources}


def collect(config, previous, now, details=None):
    citations = collect_citations(config, previous, now, details)

    old_repos = {r["source"].lower(): r for r in previous.get("github", {}).get("repositories", [])}
    repositories = {}
    for source in dict.fromkeys(r.lower() for r in config["repositories"]):
        try:
            repo = fetch_json(f"https://api.github.com/repos/{source}")
            if repo.get("private") is not False:
                raise ValueError("Expected a public project repository")
            entry = {
                "id": count(repo["id"]), "source": source,
                "name": repo["full_name"], "stars": count(repo["stargazers_count"]),
                "url": repo["html_url"], "updatedAt": now,
            }
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError) as error:
            if source not in old_repos:
                raise RuntimeError(f"{source} unavailable and no previous data exists") from error
            entry = old_repos[source]
            count(entry["stars"])
            print(f"{source} unavailable; keeping its last successful count and date.", file=sys.stderr)
        # A repository rename or two aliases must not cause double counting.
        repositories[entry["id"]] = entry

    entries = sorted(repositories.values(), key=lambda r: (-r["stars"], r["name"].lower()))
    if not entries:
        raise ValueError("No projects configured")
    return {
        "schemaVersion": 1,
        "citations": citations,
        "github": {
            "value": sum(r["stars"] for r in entries),
            "updatedAt": min(r["updatedAt"] for r in entries),
            "repositories": entries,
            "url": "https://github.com/Yofuria",
        },
        "generatedAt": now,
    }


def badge(label, value, updated, dark=False):
    number = f"{count(value):,}"
    value_x = 114 if label == "Scholar citations" else 94
    width = value_x + len(number) * 7 + 11
    paper, rule, muted, ink = (
        ("#0d1117", "#30363d", "#9198a1", "#f0f6fc") if dark
        else ("#ffffff", "#e8eaed", "#646a70", "#24282c")
    )
    title = escape(f"{label}: {number}. Updated {updated}.")
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="26" viewBox="0 0 {width} 26" role="img" aria-labelledby="title">
  <title id="title">{title}</title>
  <rect x="0.5" y="0.5" width="{width - 1}" height="25" rx="4" fill="{paper}" stroke="{rule}"/>
  <g font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Arial,sans-serif" font-size="12">
    <text x="10" y="17" fill="{muted}">{escape(label)}</text>
    <text x="{value_x}" y="17" fill="{ink}" font-weight="600" font-family="SFMono-Regular,Consolas,monospace">{number}</text>
  </g>
</svg>
'''


def update_readme_citation_link(text, url):
    start_marker = "<!-- citations-badge:start -->"
    end_marker = "<!-- citations-badge:end -->"
    start = text.index(start_marker)
    end = text.index(end_marker, start) + len(end_marker)
    block = f'''{start_marker}
<a href="{escape(url, quote=True)}"><picture><source media="(prefers-color-scheme: dark)" srcset="metrics/citations-dark.svg"><img src="metrics/citations.svg" alt="Scholar citations" height="26"></picture></a>
{end_marker}'''
    return text[:start] + block + text[end:]


def write_outputs(stats):
    profile_readme = ROOT / "README.md"
    updated_readme = update_readme_citation_link(profile_readme.read_text(), stats["citations"]["url"])
    OUTPUT.mkdir(exist_ok=True)
    # Collect and validate every source before replacing any generated files.
    (OUTPUT / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n")
    for filename, label, metric in [
        ("citations", "Scholar citations", stats["citations"]),
        ("project-stars", "Project stars", stats["github"]),
    ]:
        for dark in (False, True):
            suffix = "-dark" if dark else ""
            (OUTPUT / f"{filename}{suffix}.svg").write_text(badge(label, metric["value"], metric["updatedAt"], dark))

    rows = "\n".join(
        f"| [{r['name']}]({r['url']}) | {r['stars']:,} | {r['updatedAt']} |"
        for r in stats["github"]["repositories"]
    )
    report = ""
    if os.environ.get("CITEBEAT_ENABLED") == "true":
        report = """ [Citation history](https://xiaobowang.com/pages/citations.html) tracks individual papers and estimates the union of citing works using titles, DOIs and arXiv IDs.

The history starts on October 28, 2026. Paper-level tracking and cross-source matching began on December 14, 2026. Different versions of a publication can share a title. The report combines those records and counts a citing work once per cited paper in the combined view. Missing lists are marked as partial.

Optional [CiteBeat](https://github.com/sci-m-wang/CiteBeat) uploads use the GitHub Pages destination `Yofuria/Yofuria`, branch `main`, file `metrics/citebeat.json`. The workflow accepts a newer, complete Google Scholar or Semantic Scholar snapshot for the configured author. Combined estimates stay separate from the badge comparison."""
    (OUTPUT / "README.md").write_text(f'''# Profile metrics

These badges share the same data on [my website](https://xiaobowang.com/) and [GitHub profile](https://github.com/Yofuria).{report}

**Scholar citations: {stats['citations']['value']:,}** · Last successfully collected: {stats['citations']['updatedAt']}.

**Project stars: {stats['github']['value']:,}** across {len(stats['github']['repositories'])} listed open-source projects, including organization repositories. Each repository is counted once, using its stable GitHub ID. This is a project total, not stars owned by the personal account or a count of unique people.

| Repository | Stars | Last successfully checked (UTC) |
| --- | ---: | --- |
{rows}

The workflow attempts updates twice daily at 00:00 and 12:00 China time (16:00 and 04:00 UTC), and supports manual runs. It compares Google Scholar and Semantic Scholar on every update and displays the larger count. The citations badge links to the corresponding author profile; ties prefer Google Scholar. A failed source keeps its previous value and timestamp. If it has no snapshot, the available source is used; if neither has valid data, all published output is left untouched.

To change the scope, edit [`config.json`](config.json). The list covers repositories linked from the website's publications/projects and GitHub profile. `LLM-Memory-Survey` is now `Awesome-AI-Memory`; the stable repository ID prevents duplicate counts after renames.

The website fetches [`stats.json`](stats.json); GitHub displays the generated light/dark SVGs. The workflow also updates the citations link in the profile README when the selected author profile changes. The Google Scholar crawler in the website repository uses SerpApi. Semantic Scholar uses its official API to sum citation counts across the complete author paper list, deduplicated by paper ID, matching the website's displayed total. The API's author-level `citationCount` can differ from that sum. Missing papers or invalid counts retain the previous successful snapshot. No additional API key is needed in this profile repository.
''')
    profile_readme.write_text(updated_readme)


def main():
    config = json.loads((OUTPUT / "config.json").read_text())
    path = OUTPUT / "stats.json"
    previous = json.loads(path.read_text()) if path.exists() else {}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    details = {} if os.environ.get("CITEBEAT_ENABLED") == "true" else None
    stats = collect(config, previous, now, details)
    if details is not None:
        try:
            update_history(OUTPUT, stats, details, fetch_json)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            print(f"::warning::Unable to refresh citation history ({type(error).__name__}).")
    write_outputs(stats)
    print(f"Published metrics: {stats['citations']['value']} citations; {stats['github']['value']} project stars.")


if __name__ == "__main__":
    main()
