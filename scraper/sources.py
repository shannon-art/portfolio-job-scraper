"""Fetchers for each applicant tracking system (ATS).

Each fetcher takes a company's ATS slug and returns a list of dicts with the
same keys, so the rest of the scraper doesn't care where a job came from.
"""
import json
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone

UA = "portfolio-job-board/1.0"


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def job(source, slug, job_id, title, url, location="", department="",
        employment_type="", remote=None, salary="", posted=None):
    return {
        "source_job_id": f"{source}:{slug}:{job_id}",
        "source": source,
        "title": (title or "").strip(),
        "url": url,
        "location": (location or "").strip(),
        "department": (department or "").strip(),
        "employment_type": (employment_type or "").strip(),
        "remote": remote,  # "Remote" | "Hybrid" | "On-site" | None
        "salary": salary or "",
        "posted": posted,  # YYYY-MM-DD or None
    }


def _date(value):
    """Accepts ISO strings or epoch milliseconds; returns YYYY-MM-DD."""
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    return str(value)[:10]


def _workplace(value):
    v = (value or "").lower().replace("_", "").replace("-", "")
    if "remote" in v:
        return "Remote"
    if "hybrid" in v:
        return "Hybrid"
    if "onsite" in v or "inoffice" in v:
        return "On-site"
    return None


def greenhouse(slug):
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    out = []
    for j in data.get("jobs", []):
        depts = ", ".join(d["name"] for d in j.get("departments", []) if d.get("name"))
        out.append(job("greenhouse", slug, j["id"], j.get("title"), j.get("absolute_url"),
                       (j.get("location") or {}).get("name"), depts,
                       posted=_date(j.get("first_published") or j.get("updated_at"))))
    return out


def lever(slug):
    data = get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    out = []
    for j in data:
        cat = j.get("categories") or {}
        salary = ""
        sr = j.get("salaryRange")
        if sr and sr.get("min") and sr.get("max"):
            salary = f"{sr.get('currency', '')} {sr['min']:,}–{sr['max']:,}".strip()
        out.append(job("lever", slug, j["id"], j.get("text"), j.get("hostedUrl"),
                       cat.get("location"), cat.get("team") or cat.get("department"),
                       cat.get("commitment"), _workplace(j.get("workplaceType")),
                       salary, _date(j.get("createdAt"))))
    return out


def ashby(slug):
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        remote = "Remote" if j.get("isRemote") else _workplace(j.get("workplaceType"))
        comp = (j.get("compensation") or {}).get("compensationTierSummary") or ""
        out.append(job("ashby", slug, j["id"], j.get("title"), j.get("jobUrl"),
                       j.get("location"), j.get("department") or j.get("team"),
                       j.get("employmentType"), remote, comp, _date(j.get("publishedAt"))))
    return out


def rippling(slug):
    data = get_json(f"https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs")
    out = []
    for j in data:
        loc = j.get("workLocation") or {}
        dept = j.get("department") or {}
        location = loc.get("label") if isinstance(loc, dict) else str(loc)
        out.append(job("rippling", slug, j.get("uuid") or j.get("id"), j.get("name"), j.get("url"),
                       location, dept.get("label") if isinstance(dept, dict) else dept,
                       remote=_workplace(location)))
    return out


def gem(slug):
    data = get_json(f"https://api.gem.com/job_board/v0/{slug}/job_posts/")
    out = []
    for j in data:
        depts = ", ".join(d.get("name", "") for d in j.get("departments", []))
        out.append(job("gem", slug, j["id"], j.get("title"), j.get("absolute_url"),
                       (j.get("location") or {}).get("name"), depts,
                       j.get("employment_type"), _workplace(j.get("location_type")),
                       posted=_date(j.get("first_published_at") or j.get("created_at"))))
    return out


def breezy(slug):
    data = get_json(f"https://{slug}.breezy.hr/json")
    out = []
    for j in data:
        loc = j.get("location") or {}
        remote = "Remote" if loc.get("is_remote") else None
        out.append(job("breezy", slug, j["id"], j.get("name"), j.get("url"),
                       loc.get("name"), j.get("department"),
                       (j.get("type") or {}).get("name"), remote,
                       posted=_date(j.get("published_date"))))
    return out


def workable(slug):
    data = get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
    out = []
    for j in data.get("jobs", []):
        location = ", ".join(x for x in [j.get("city"), j.get("state"), j.get("country")] if x)
        out.append(job("workable", slug, j.get("shortcode"), j.get("title"), j.get("url"),
                       location, j.get("department"), j.get("employment_type"),
                       "Remote" if j.get("telecommuting") else None,
                       posted=_date(j.get("published_on"))))
    return out


def teamtailor(slug):
    """Teamtailor career sites publish an RSS feed. Slug is the careers domain, e.g. careers.soona.co."""
    req = urllib.request.Request(f"https://{slug}/jobs.rss", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        root = ET.fromstring(r.read())
    out = []
    for item in root.iter("item"):
        def text(tag):
            el = next((e for e in item if e.tag == tag or e.tag.endswith("}" + tag)), None)
            return " ".join(t.strip() for t in el.itertext() if t.strip()) if el is not None else ""
        link = text("link")
        posted = None
        try:
            posted = parsedate_to_datetime(text("pubDate")).strftime("%Y-%m-%d")
        except Exception:
            pass
        status = text("remoteStatus").lower()
        remote = {"fully": "Remote", "hybrid": "Hybrid", "none": "On-site"}.get(status)
        out.append(job("teamtailor", slug, text("guid") or link, text("title"), link,
                       text("locations"), text("department"), remote=remote, posted=posted))
    return out


def scalis(slug):
    """Scalis boards embed their job data in the page; read title, URL, location and salary from it."""
    import re
    req = urllib.request.Request(f"https://{slug}.scalis.ai/jobs", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read().decode("utf-8", "replace").replace('\\"', '"')
    out, seen = [], set()
    for m in re.finditer(r'"title":"([^"]+)","trackingId":"[^"]*","url":"(https://[^"]+/job/([0-9a-f-]{36}))"', raw):
        title, url, job_id = m.groups()
        if job_id in seen:
            continue
        seen.add(job_id)
        before = raw[max(0, m.start() - 1500):m.start()]
        city = re.findall(r'"city":"([^"]*)"', before)
        state = re.findall(r'"state":"([^"]*)"', before)
        location = ", ".join(x for x in [city[-1] if city else "", state[-1] if state else ""] if x)
        sal = re.findall(r'"min":(\d+),"max":(\d+),"currency":"([A-Z]+)"', before)
        salary = f"{sal[-1][2]} {int(sal[-1][0]):,}–{int(sal[-1][1]):,}" if sal else ""
        remote = _workplace(next(iter(re.findall(r'"(?:workplaceType|locationType|remoteType)":"([A-Z_]+)"', before)[-1:]), ""))
        out.append(job("scalis", slug, job_id, title, url, location, remote=remote, salary=salary))
    return out


def adp(slug):
    """ADP Workforce Now career centers. Slug is one or more ADP 'cid' values, comma-separated."""
    out, seen = [], set()
    for cid in [c.strip() for c in slug.split(",") if c.strip()]:
        skip, total = 0, None
        while total is None or skip < total:
            url = ("https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/"
                   f"job-requisitions?cid={cid}&lang=en_US&$top=20&$skip={skip}")
            data = get_json(url)
            total = (data.get("meta") or {}).get("totalNumber", 0)
            reqs = data.get("jobRequisitions") or []
            if not reqs:
                break
            for r in reqs:
                fields = {f["nameCode"]["codeValue"]: f.get("stringValue")
                          for f in (r.get("customFieldGroup") or {}).get("stringFields", [])}
                ext_id = fields.get("ExternalJobID") or r.get("itemID")
                if ext_id in seen:
                    continue
                seen.add(ext_id)
                locs = [(l.get("nameCode") or {}).get("shortName", "").strip()
                        for l in r.get("requisitionLocations") or []]
                location = "; ".join(l.removesuffix(", US") for l in locs if l)
                link = ("https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html"
                        f"?cid={cid}&ccId=19000101_000001&lang=en_US&jobId={ext_id}")
                out.append(job("adp", cid[:8], ext_id, r.get("requisitionTitle"), link, location,
                               employment_type=(r.get("workLevelCode") or {}).get("shortName", ""),
                               remote=_workplace(location),
                               salary=(fields.get("SalaryRange") or "").strip(),
                               posted=_date(r.get("postDate"))))
            skip += len(reqs)
    return out


FETCHERS = {
    "Greenhouse": greenhouse,
    "Lever": lever,
    "Ashby": ashby,
    "Rippling": rippling,
    "Gem": gem,
    "Breezy": breezy,
    "Workable": workable,
    "Teamtailor": teamtailor,
    "Scalis": scalis,
    "ADP": adp,
}
