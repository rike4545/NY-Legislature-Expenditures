#!/usr/bin/env python3
"""Attach offices, contact details, posts and linked central offices to member offices.

Usage:
    python3 scripts/build_members.py     (after build_data.py and build_districts.py)

Inputs:
    data/geo/<chamber>-district-contacts.json  NYS GIS district layer attributes: member's Albany
                                               phone and email, district office address and phone
    data/roles/<chamber>.csv                   current leadership, committee and caucus posts
                                               (Assembly: nyassembly.gov/comm and Wikipedia;
                                               Senate: Wikipedia, 2025-2026 session)
    data/roles/office_links.csv                posts that direct a central office in the reports
                                               (e.g. Ways and Means chair -> ASSEMBLY WAYS AND
                                               MEANS COMMITTEE)
    data/ballotpedia/<chamber>.csv             "assumed office" date (Ballotpedia: date the member took
                                               the current district number)
    data/elections/2026.csv, sources.csv       Nov 3, 2026 outcome per seat that changes hands or is
                                               close, from the listed sources (unofficial results)
    data/raw/disclosures/fds_<year>_links.tsv  each legislator's annual financial disclosure statement
                                               on ethics.ny.gov (chamber, page slug), from the state
                                               ethics commission's listing
Output:
    data/<chamber>/members.json  {office name: {district, contact, roles: [{role, kind}], offices: [...],
                                  assumedOffice, election: {status, note, successor, successorParty, sources}}}

Names in the role lists are matched to member offices by surname (any part of a compound
surname), with the first initial breaking ties. Unmatched names are reported.
"""
import csv
import json
import pathlib
import re
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP = {"jr", "sr", "ii", "iii", "iv", "dr", "senator", "sen", "mr", "ms", "mrs"}


def words(s: str) -> list:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return [w for w in re.sub(r"[-.,']", " ", s).split() if w not in SKIP and len(w) > 1]


def attach_disclosures(chamber: str, out: dict, members: list) -> None:
    """Link each member to their latest financial disclosure statement on ethics.ny.gov.
    A page slug is last-[suffix]-first-[middle]-fds-<year>; it matches a member when its first word
    (the last name, apostrophes dropped) and another of its words are in the member's name."""
    def key_words(s: str) -> set:
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("'", "")
        return {w for w in re.sub(r"[^a-z]+", " ", s).split() if w not in SKIP and len(w) > 1}
    files = sorted((ROOT / "data/raw/disclosures").glob("fds_*_links.tsv"))
    if not files:
        return
    year = int(re.search(r"fds_(\d{4})_links", files[-1].name).group(1))
    slugs = [line.rstrip("\n").split("\t")[1] for line in open(files[-1], encoding="utf-8")
             if line.split("\t")[0] == chamber]
    # Misspelled last names in the commission's page addresses.
    typos = {"harkham": "harckham", "depietro": "dipietro"}
    # Names the statement gives differently from the payroll name, checked by hand.
    by_hand = {"krueger-liz": "SENATOR ELIZABETH KRUEGER", "rivera-j-gustavo": "SENATOR JOSE G. RIVERA",
               "mccants-baskin-april": "SENATOR APRIL N. M. BASKIN"}
    sw_of = {slug: [typos.get(w, w) for w in slug.replace(f"-fds-{year}", "").split("-") if w not in SKIP and len(w) > 1]
             for slug in slugs}
    mw_of = {unit: key_words(unit) for unit in members}
    found = {}
    for unit, mw in mw_of.items():
        hits = [slug for slug, sw in sw_of.items() if sw and sw[0] in mw and any(w in mw for w in sw[1:])]
        if len(hits) == 1:
            found[unit] = hits[0]
    # Second pass for nicknames (Liz for Elizabeth) and hyphenated names: a last-name word that
    # fits one member, whose first name starts with the same letter as the statement's.
    for slug, sw in sw_of.items():
        if slug in found.values():
            continue
        fits = [u for u, mw in mw_of.items() if u not in found and any(w in mw for w in sw)
                and any(x[0] == w[0] for w in sw for x in mw if w not in mw)]
        if len(fits) == 1:
            found[fits[0]] = slug
    for slug in slugs:
        unit = by_hand.get(slug.replace(f"-fds-{year}", ""))
        if unit in mw_of and unit not in found:
            found[unit] = slug
    for unit, slug in found.items():
        out.setdefault(unit, {})["disclosure"] = {"year": year, "url": f"https://ethics.ny.gov/{slug}"}
    print(f"{chamber}: {sum(1 for v in out.values() if 'disclosure' in v)} members linked to {year} financial disclosures")


def match(name: str, members: list):
    w = words(name)
    first, lasts = w[0], w[1:]
    cands = [m for m in members if any(x in words(m) for x in lasts)]
    if len(cands) > 1:
        cands = [m for m in cands if any(x[0] == first[0] for x in words(m) if x not in lasts)]
    return cands[0] if len(cands) == 1 else None


def attach_socialists(chamber: str, out: dict, districts: list) -> None:
    """Tag members listed as NYC-DSA Socialists in Office (data/raw/socialists/nycdsa_sios.tsv)
    and set each member's caucus from the district layer's party (the conference they sit with)."""
    path = ROOT / "data/raw/socialists/nycdsa_sios.tsv"
    if path.exists():
        for r in csv.DictReader(open(path, encoding="utf-8"), delimiter="\t"):
            if r["chamber"] != chamber:
                continue
            if r["unit"] not in out:
                print(f"  socialist list: no member record for {r['listed_as']} ({chamber} {r['district']})")
                continue
            out[r["unit"]]["socialist"] = {"org": "NYC-DSA", "source": r["source"], "retrieved": r["retrieved"]}
    for d in districts:
        unit = d.get("unitName")
        if unit in out and d.get("party"):
            out[unit]["caucus"] = d["party"]


def build(chamber: str) -> None:
    periods = sorted((ROOT / f"data/{chamber}/periods").glob("*.json"))
    latest = json.loads(periods[-1].read_text())
    current = [u["name"] for u in latest["units"] if u["kind"] == "member"]
    districts = json.loads((ROOT / f"data/{chamber}/districts.json").read_text())
    by_district = {d["district"]: d["unitName"] for d in districts}

    out = {}
    contacts = json.loads((ROOT / f"data/geo/{chamber}-district-contacts.json").read_text())["features"]
    for f in contacts:
        a = f["attributes"]
        unit = by_district.get(a["DISTRICT"])
        if not unit:
            continue
        addr = ", ".join(x for x in [a.get("ADDRESS"), a.get("ADDRESS2")] if x)
        out.setdefault(unit, {})["district"] = a["DISTRICT"]
        out[unit]["contact"] = {
            "albanyPhone": a.get("PHONE") or "", "email": a.get("EMAIL") or "",
            "districtPhone": a.get("DIST_PHONE") or "",
            "districtOffice": ", ".join(x for x in [addr, a.get("CITY"), f"{a.get('STATE') or ''} {a.get('ZIP') or ''}".strip()] if x),
            # The district layer supplies the member's public district-office contact.
            # The linked chamber directory provides member-specific Albany room details.
            "albanyOffice": ("Legislative Office Building (member room in directory), Albany, NY 12248" if chamber == "assembly"
                             else "Legislative Office Building (member room in directory), Albany, NY 12247"),
            "sourceUrl": ("https://assembly.state.ny.us/mem/" if chamber == "assembly"
                          else "https://www.nysenate.gov/sites/default/files/pdfs/9-2-26-member-directory.pdf"),
            "sourceLabel": ("Official Assembly member directory" if chamber == "assembly"
                            else "Official Senate Secretary's office directory (2026)"),
        }

    links = {}
    for r in csv.DictReader(open(ROOT / "data/roles/office_links.csv", encoding="utf-8")):
        if r["chamber"] == chamber:
            links.setdefault(r["role"], []).append(r["office"])
    unmatched = []
    for r in csv.DictReader(open(ROOT / f"data/roles/{chamber}.csv", encoding="utf-8")):
        unit = match(r["name"], current)
        if not unit:
            unmatched.append(r["name"])
            continue
        m = out.setdefault(unit, {})
        m.setdefault("roles", []).append({"role": r["role"], "kind": r["kind"]})
        for office in links.get(r["role"], []):
            if office not in m.setdefault("offices", []):
                m["offices"].append(office)

    for r in csv.DictReader(open(ROOT / f"data/ballotpedia/{chamber}.csv", encoding="utf-8")):
        unit = by_district.get(int(r["district"]))
        if not unit or not any(w in words(unit) for w in words(r["name"])[1:]):
            unit = match(r["name"], current)
        if unit:
            out.setdefault(unit, {})["assumedOffice"] = r["assumed_office"]
        else:
            unmatched.append("ballotpedia: " + r["name"])

    for r in csv.DictReader(open(ROOT / "data/elections/2026.csv", encoding="utf-8")):
        if r["chamber"] != chamber:
            continue
        unit = match(r["incumbent"], current)
        if not unit:
            unmatched.append("election: " + r["incumbent"])
            continue
        out.setdefault(unit, {})["election"] = {
            "status": r["status"], "note": r["note"], "successor": r["successor"],
            "successorParty": r["successor_party"], "sources": r["source"].split(";"),
        }

    # Official profile page on nysenate.gov / nyassembly.gov (lists fetched Nov 12, 2026).
    for r in csv.DictReader(open(ROOT / "data/roles/official_profiles.csv", encoding="utf-8")):
        if r["chamber"] == chamber and by_district.get(int(r["district"])):
            out.setdefault(by_district[int(r["district"])], {})["profileUrl"] = r["url"]

    attach_disclosures(chamber, out, current)
    attach_socialists(chamber, out, districts)
    attach_boe(chamber, out, by_district)

    (ROOT / f"data/{chamber}/members.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    n_roles = sum(len(v.get("roles", [])) for v in out.values())
    print(f"{chamber}: {sum(1 for v in out.values() if 'contact' in v)} offices with contacts, {n_roles} posts, "
          f"{sum(len(v.get('offices', [])) for v in out.values())} linked central offices")
    for n in unmatched:
        print("  no current member office for", n)


CHANGE = {"retiring", "other_office", "lost_primary"}  # seats the general-election count can't keep
CLOSE = 0.02  # margins under two points of the votes cast are treated as not yet decided
CLOSE_PARTIAL = 0.05  # ... or under five points while election districts are still unreported


def is_incumbent(cand: str, unit_words: set) -> bool:
    w = words(cand)[1:]
    return any(x in unit_words for x in w if len(x) > 2) or "".join(w) in unit_words or "".join(w[-2:]) in unit_words


def attach_boe(chamber: str, out: dict, by_district: dict) -> None:
    """Add the State Board of Elections' unofficial Nov 3 count to each member office.

    The status from the State Board count replaces the news-sourced general-election status;
    retirements, other-office runs and primary losses stay as the sources reported them.
    """
    path = ROOT / f"data/elections/boe_2026_{chamber}.json"
    if not path.exists():
        return
    boe = json.loads(path.read_text())
    changed = []
    for d, rep, eds, cands, total in boe["districts"]:
        unit = by_district.get(d)
        if not unit or not cands:
            continue
        cands = sorted(cands, key=lambda c: -c[2])
        uw = set(words(unit))
        inc = next((i for i, c in enumerate(cands) if is_incumbent(c[0], uw)), None)
        m = out.setdefault(unit, {})
        m["boe"] = {"asOf": boe["as_of"], "reporting": [rep, eds], "total": total,
                    "cands": [[n, pty, v] for n, pty, v in cands[:3]], "incumbent": inc}
        e = m.get("election")
        if e and e["status"] in CHANGE:
            if not e.get("successor") and inc is None:
                e["successor"], e["successorParty"] = cands[0][0], cands[0][1].split("/")[0]
                e["sources"] = e["sources"] + ["boe"]
            continue
        lead = cands[0][2] - (cands[1][2] if len(cands) > 1 else 0)
        margin = lead / total if total else 1
        close = margin < (CLOSE_PARTIAL if rep is not None and rep < eds else CLOSE)
        if inc is None:
            status, note = "not_on_ballot", "Not on the Nov 3 ballot"
            succ = cands[0]
        elif inc == 0:
            status = "leading_close" if close else "held"
            note, succ = "", None
        else:
            status = "trailing" if close else "lost_general"
            note, succ = "", cands[0]
        old = e["status"] if e else "held"
        if old != status:
            changed.append(f"{chamber} {d}: {old} -> {status} ({cands[0][0]} leads by {lead:,})")
        m["election"] = {"status": status, "note": note,
                         "successor": succ[0] if succ else "", "successorParty": succ[1].split("/")[0] if succ else "",
                         "sources": ["boe"]}
    for c in changed:
        print("  State Board count changes", c)

    # Party makeup now and after the election: one row per district.
    dists = json.loads((ROOT / f"data/{chamber}/districts.json").read_text())
    now = {d["district"]: {"Democratic": "D", "Republican": "R"}.get(d.get("party") or "", "V" if not d.get("unitName") else "O") for d in dists}
    rows = []
    for d, rep, eds, cands, total in boe["districts"]:
        if not cands:
            continue
        cands = sorted(cands, key=lambda c: -c[2])
        lead = cands[0][2] - (cands[1][2] if len(cands) > 1 else 0)
        margin = lead / total if total else 1
        close = margin < (CLOSE_PARTIAL if rep is not None and rep < eds else CLOSE)
        party = {"DEM": "D", "REP": "R"}.get(cands[0][1].split("/")[0], "O")
        rows.append([d, now.get(d, "V"), party, 0 if close else 1, round(margin * 100, 2), cands[0][0]])
    (ROOT / f"data/{chamber}/makeup.json").write_text(json.dumps({
        "asOf": boe["as_of"], "seats": len(dists), "majority": len(dists) // 2 + 1,
        "fields": ["district", "nowParty", "leaderParty", "decided", "marginPts", "leader"], "districts": rows}, separators=(",", ":")))


if __name__ == "__main__":
    import subprocess
    import sys

    for c in ("assembly", "senate"):
        build(c)
        # Headshots are resolved from each member's official NYS profile page.
        subprocess.run([sys.executable, str(ROOT / "scripts/build_headshots.py"), "--chamber", c], check=True)
    src = {r["key"]: r for r in csv.DictReader(open(ROOT / "data/elections/sources.csv", encoding="utf-8"))}
    (ROOT / "data/election_sources.json").write_text(json.dumps(src, ensure_ascii=False, indent=1))
