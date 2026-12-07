#!/usr/bin/env python3
"""Resolve official NYS legislator headshots from each member's official profile page.

Only image elements explicitly labelled as a headshot are accepted. The image URL and
official profile URL are stored in members.json; missing or ambiguous images are omitted.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
import json
import sys

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = {"assembly.state.ny.us", "www.assembly.state.ny.us",
           "nyassembly.gov", "www.nyassembly.gov", "nysenate.gov", "www.nysenate.gov"}


class HeadshotParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.candidates = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag.lower() != "img":
            return
        alt = (a.get("alt") or "").strip().lower()
        if "headshot" not in alt and "official portrait" not in alt:
            return
        raw = a.get("src") or a.get("data-src") or a.get("data-original")
        if not raw and a.get("srcset"):
            raw = a["srcset"].split(",")[0].strip().split(" ")[0]
        if raw:
            self.candidates.append((raw, a.get("alt", "")))


def allowed_url(url):
    p = urlparse(url)
    return p.scheme == "https" and p.hostname in ALLOWED


def resolve(item):
    name, member = item
    profile = member.get("profileUrl")
    if not profile or not allowed_url(profile):
        return name, None
    try:
        req = Request(profile, headers={"User-Agent": "NY-Legislature-Expenditures/1.0 (public-records research)"})
        with urlopen(req, timeout=18) as response:
            final_url = response.geturl()
            if not allowed_url(final_url):
                return name, None
            html = response.read(3_000_000).decode("utf-8", "replace")
        parser = HeadshotParser()
        parser.feed(html)
        for raw, alt in parser.candidates:
            image_url = urljoin(final_url, raw)
            if allowed_url(image_url):
                return name, {"url": image_url, "source": profile, "alt": alt or f"Official portrait of {name}"}
    except Exception as exc:
        print(f"  Could not resolve {name}: {exc}", file=sys.stderr)
    return name, None


def build(chamber):
    path = ROOT / f"data/{chamber}/members.json"
    members = json.loads(path.read_text(encoding="utf-8"))
    targets = [(name, m) for name, m in members.items() if m.get("profileUrl")]
    found = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(resolve, item) for item in targets]
        for future in as_completed(futures):
            name, photo = future.result()
            if photo:
                members[name]["headshot"] = photo
                found += 1
            else:
                members[name].pop("headshot", None)
    path.write_text(json.dumps(members, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{chamber}: verified {found}/{len(targets)} official headshots; missing photos use initials")


if __name__ == "__main__":
    requested = sys.argv[1:] or ["--chamber", "all"]
    chamber = requested[1] if len(requested) > 1 and requested[0] == "--chamber" else "all"
    for c in (["assembly", "senate"] if chamber == "all" else [chamber]):
        if c not in ("assembly", "senate"):
            raise SystemExit("Use --chamber assembly|senate|all")
        build(c)
