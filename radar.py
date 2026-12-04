"""Daily GitHub radar for economists.

1. Searches GitHub for recently created repositories that match the queries in config.json.
2. Reads the README of each watched list repository and records links that were not there before.

Results go to docs/data/*.json, which docs/index.html reads. Standard library only.
"""

import datetime as dt
import email.utils
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "docs" / "data"
API = "https://api.github.com"
KST = dt.timezone(dt.timedelta(hours=9))

MD_LINK = re.compile(r"(?<!!)\[([^\[\]]*)\]\((https?://[^)\s]+)\)")
HTML_LINK = re.compile(r"<a\s[^>]*href=\"(https?://[^\"]+)\"[^>]*>(.*?)</a>", re.I | re.S)
RST_LINK = re.compile(r"`([^`<]*?)\s*<(https?://[^>\s]+)>`_{1,2}")
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
BARE_URL = re.compile(r"https?://[^\s<>()\[\]{}|`\"']+")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
RST_UNDERLINE = re.compile(r"^([-=~^*+\"'`#])\1{2,}\s*$")
TAG = re.compile(r"<[^>]+>")


def normalize(url):
    return url.strip().rstrip("/")


def clean(text):
    text = MD_LINK.sub(r"\1", text)
    return TAG.sub("", text).strip()


def parse_links(markdown):
    """Return {url: {"text", "section"}} for every absolute link, with the nearest heading above it.

    Reads Markdown links, HTML anchors, reStructuredText links and bare URLs (e.g. in tables);
    headings may be Markdown (#) or reStructuredText (underlined). Images are skipped.
    """
    links = {}
    section = ""
    lines = markdown.splitlines()
    for i, line in enumerate(lines):
        m = HEADING.match(line)
        if m:
            section = clean(m.group(2))
            continue
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if line.strip() and not line[0].isspace() and RST_UNDERLINE.match(nxt) and len(nxt.strip()) >= len(line.strip()):
            section = clean(line)
            continue
        rest = IMAGE.sub("", line)
        found = [(u, t) for t, u in MD_LINK.findall(rest)]
        found += HTML_LINK.findall(rest)
        found += [(u, t) for t, u in RST_LINK.findall(rest)]
        rest = TAG.sub("", RST_LINK.sub("", HTML_LINK.sub("", MD_LINK.sub("", rest))))
        bare = [m.group().rstrip(".,;:*_") for m in BARE_URL.finditer(rest)
                if not rest.startswith("{", m.end())]
        if bare:
            row = " · ".join(c.strip() for c in BARE_URL.sub("", rest).split("|") if c.strip(" *-"))
            found += [(u, row) for u in bare]
        for url, text in found:
            url = normalize(url)
            if url not in links:
                links[url] = {"text": clean(text)[:200], "section": section}
    return links


def watch_spec(entry):
    """A watch entry is "owner/repo" or {"repo", "sections"?, "exclude"?}."""
    if isinstance(entry, str):
        return entry, None, []
    return entry["repo"], entry.get("sections"), entry.get("exclude", [])


def filter_sections(links, sections):
    wanted = {s.casefold() for s in sections}
    return {u: l for u, l in links.items() if l["section"].casefold() in wanted}


def exclude_urls(links, patterns):
    return {u: l for u, l in links.items() if not any(p in u for p in patterns)}


def drop_noise(links, repo):
    repo_path = re.compile(rf"/{re.escape(repo)}(?:\.git)?(?:/|$)", re.I)
    meta_pages = {"commits", "pulls", "issues", "actions", "stargazers", "network",
                  "graphs", "releases", "tags", "forks", "watchers", "compare"}

    def is_noise(url):
        try:
            parsed = urllib.parse.urlsplit(url)
        except ValueError:
            return False
        if parsed.scheme not in ("http", "https") or parsed.hostname not in ("github.com", "www.github.com"):
            return False
        if "/actions/workflows/" in parsed.path:
            return True
        match = repo_path.match(parsed.path)
        if not match:
            return False
        path = parsed.path[match.end():]
        if not path or path.partition("/")[0] in meta_pages or path.startswith("pull/"):
            return True
        return re.fullmatch(r"(?:blob|tree)/[^/]+/(?:[^/]+/)*(?:CONTRIBUTING|CODE_OF_CONDUCT|LICENSE)"
                            r"(?:\.(?:md|txt))?/?", path, re.I) is not None

    return {u: l for u, l in links.items() if not is_noise(u)}


def merge_watch(old, links, today, now=None):
    """Merge freshly parsed README links into the stored state of one watched repo."""
    first_seen = today
    if old is None:
        old = {"baseline_date": today, "links": {}}
    elif today == old["baseline_date"]:
        clock = dt.datetime.now(KST) if now is None else now.astimezone(KST)
        first_seen = f"{today}T{clock:%H:%M}"
    stored = old["links"]
    for url, info in links.items():
        if url in stored:
            stored[url].update(info)
            stored[url].pop("removed", None)
        else:
            stored[url] = dict(info, first_seen=first_seen)
    for url, info in stored.items():
        if url not in links and "removed" not in info:
            info["removed"] = today
    return old


def merge_repo(repos, item, query, today):
    name = item["full_name"]
    r = repos.get(name) or {"first_seen": today, "queries": []}
    r.update(
        url=item["html_url"],
        description=item.get("description") or "",
        stars=item.get("stargazers_count", 0),
        topics=item.get("topics", []),
        language=item.get("language") or "",
        created_at=item.get("created_at", "")[:10],
        pushed_at=item.get("pushed_at", "")[:10],
    )
    if query not in r["queries"]:
        r["queries"].append(query)
    repos[name] = r
    return repos


KEYWORD_QUERIES = {"economists in:name,description", "economics data in:name,description"}
MAGAZINE = re.compile(r"the economist\b|magazine", re.I)


def mark_hidden(repos, hide):
    """Flag repos to leave out of the page and feed. They stay in repos.json so they are not re-added.

    Hidden: names in config "hide", and repos found only by keyword queries whose name or
    description mentions the magazine (The Economist).
    """
    hide = {h.casefold() for h in hide}
    for name, r in repos.items():
        keyword_only = not set(r["queries"]) - KEYWORD_QUERIES
        r["hidden"] = name.casefold() in hide or (
            keyword_only and bool(MAGAZINE.search(name + " " + r["description"])))


def build_feed(repos, watch, site, limit=100):
    """RSS 2.0 feed of new repositories and links added to watched lists after their baseline."""
    items = []
    for name, r in repos.items():
        if r.get("hidden"):
            continue
        items.append((r["first_seen"], f"[새 저장소] {name}", r["url"], f"repo:{name}",
                      f"★ {r['stars']} · 만든 날 {r['created_at']} · {r['description']}"))
    for name, w in watch.items():
        for url, l in w["links"].items():
            if l["first_seen"] > w["baseline_date"] and "removed" not in l:
                where = f"{name} › {l['section']}" if l["section"] else name
                items.append((l["first_seen"], f"[{where}] {l['text'] or url}", url, f"link:{name}:{url}",
                              f"{w['url']} 목록에 추가된 링크: {url}"))
    items.sort(key=lambda i: (i[0], i[1]), reverse=True)

    def pub(day):
        return email.utils.format_datetime(dt.datetime.fromisoformat(day).replace(tzinfo=KST))

    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<rss version="2.0"><channel>',
           "<title>Econ GitHub Radar</title>", f"<link>{escape(site)}</link>",
           "<description>경제학자에게 쓸모 있는 새 GitHub 저장소와 큐레이션 목록의 새 항목</description>",
           "<language>ko</language>"]
    for day, title, link, guid, desc in items[:limit]:
        out.append(f"<item><title>{escape(title)}</title><link>{escape(link)}</link>"
                   f'<guid isPermaLink="false">{escape(guid)}</guid><pubDate>{pub(day)}</pubDate>'
                   f"<description>{escape(desc)}</description></item>")
    out.append("</channel></rss>")
    return "\n".join(out) + "\n"


def gh(path, accept="application/vnd.github+json"):
    req = urllib.request.Request(API + path, headers={"Accept": accept, "User-Agent": "econ-github-radar"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read().decode("utf-8")
            break
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) and attempt == 1:
                time.sleep(61)  # secondary/search rate limit: wait for the next minute window
                continue
            raise
        except OSError:  # dropped connection, timeout
            if attempt == 1:
                time.sleep(5)
                continue
            raise
    return body if "raw" in accept else json.loads(body)


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save(name, obj):
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / name, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def run_search(cfg, repos, today, errors):
    s = cfg["search"]
    since = (dt.date.fromisoformat(today) - dt.timedelta(days=s["lookback_days"])).isoformat()
    hits = 0
    for query_index, q in enumerate(s["queries"]):
        full = f"{q} created:>={since} stars:>={s['min_stars']} fork:false archived:false"
        for page in range(1, 11):
            if query_index or page > 1:
                time.sleep(3)  # search API allows 30 requests per minute
            params = urllib.parse.urlencode({"q": full, "sort": "stars", "order": "desc",
                                             "per_page": 100, "page": page})
            try:
                items = gh(f"/search/repositories?{params}")["items"]
            except OSError as e:
                errors.append(f"search '{q}' page {page}: {e}")
                break
            for item in items:
                merge_repo(repos, item, q, today)
            hits += len(items)
            if len(items) < 100:
                break
    return hits


def run_watch(cfg, watch, today, errors):
    for spec in cfg["watch"]:
        name, sections, exclude = watch_spec(spec)
        try:
            meta = gh(f"/repos/{name}")
            readme = gh(f"/repos/{name}/readme", accept="application/vnd.github.raw+json")
        except OSError as e:
            errors.append(f"watch '{name}': {e}")
            continue
        links = exclude_urls(parse_links(readme), exclude)
        links = drop_noise(links, name)
        if sections:
            links = filter_sections(links, sections)
        entry = merge_watch(watch.get(name), links, today)
        entry.update(
            url=meta["html_url"],
            description=meta.get("description") or "",
            stars=meta.get("stargazers_count", 0),
            pushed_at=meta.get("pushed_at", "")[:10],
        )
        watch[name] = entry


def today_kst(now=None):
    """Return the Seoul calendar date for the current time or an aware datetime."""
    if now is None:
        now = dt.datetime.now(KST)
    return now.astimezone(KST).date().isoformat()


def main():
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    today = today_kst()
    errors = []
    repos = load("repos.json", {})
    watch = load("watch.json", {})
    hits = run_search(cfg, repos, today, errors)
    mark_hidden(repos, cfg.get("hide", []))
    run_watch(cfg, watch, today, errors)
    save("repos.json", repos)
    save("watch.json", watch)
    with open(ROOT / "docs" / "feed.xml", "w", encoding="utf-8", newline="\n") as f:
        f.write(build_feed(repos, watch, cfg["site_url"]))
    save("meta.json", {"last_run": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
                       "search_hits": hits, "errors": errors,
                       "lookback_days": cfg["search"]["lookback_days"],
                       "min_stars": cfg["search"]["min_stars"]})
    print(f"repos={len(repos)} search_hits={hits} watched={len(watch)} errors={len(errors)}")
    for e in errors:
        print("ERROR", e, file=sys.stderr)
    return 0  # The workflow checks recorded collection errors after publishing.


if __name__ == "__main__":
    sys.exit(main())
