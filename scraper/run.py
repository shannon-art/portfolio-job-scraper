"""Daily job scrape: pull jobs for every active portfolio company and sync them to Airtable.

Reads companies from the Portfolio Companies table (ATS + ATS Slug columns),
fetches each company's open jobs, then:
  - adds new jobs to the Job Board table,
  - refreshes jobs that are still listed,
  - marks jobs that disappeared as Closed.
Manual jobs (Manual box ticked) are never touched. If a company's feed errors,
its jobs are left alone that day rather than being closed by mistake.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from classify import job_function, remote_from_location, seniority
from sources import FETCHERS

BASE_ID = os.environ.get("AIRTABLE_BASE_ID", "apphyJRQfFTMLeWWc")
COMPANIES_TABLE = os.environ.get("AIRTABLE_COMPANIES_TABLE", "tblYK6gmguH2Zv7UB")
JOBS_TABLE = os.environ.get("AIRTABLE_JOBS_TABLE", "tblidU6SAYJzVkTjA")
TOKEN = os.environ.get("AIRTABLE_TOKEN")
DRY_RUN = "--dry-run" in sys.argv
TODAY = date.today().isoformat()


def airtable(method, table, params=None, body=None):
    url = f"https://api.airtable.com/v0/{BASE_ID}/{table}"
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json",
    })
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                time.sleep(0.25)  # Airtable allows 5 requests/second per base
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 4:
                time.sleep(30)
                continue
            raise RuntimeError(f"Airtable {method} {e.code}: {e.read().decode()[:500]}")


def list_all(table, fields):
    records, offset = [], None
    while True:
        params = {"fields[]": fields, "pageSize": 100}
        if offset:
            params["offset"] = offset
        page = airtable("GET", table, params)
        records += page["records"]
        offset = page.get("offset")
        if not offset:
            return records


def batched(items, n=10):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def write(method, records):
    if DRY_RUN or not records:
        return
    for chunk in batched(records):
        airtable(method, JOBS_TABLE, body={"records": chunk, "typecast": True})


def main():
    if not TOKEN and not DRY_RUN:
        sys.exit("Set AIRTABLE_TOKEN (or pass --dry-run).")

    companies = list_all(COMPANIES_TABLE, ["Company Name", "Status", "ATS", "ATS Slug", "Website", "Industry",
                                            "Website Jobs URL", "Website Link Pattern"])
    active = [c for c in companies if c["fields"].get("Status") == "Active"]

    existing = {}
    for r in list_all(JOBS_TABLE, ["Source Job ID", "Status", "Manual", "Company"]):
        key = r["fields"].get("Source Job ID")
        if key:
            existing[key] = r

    seen, fetched_ok, errors, creates, updates = set(), set(), [], [], []

    def record(c, name, jobs, label):
        sources = {j["source"] for j in jobs} or {label.lower()}
        for src in sources:
            fetched_ok.add((c["id"], src))
        print(f"{name}: {len(jobs)} jobs from {label}")
        for j in jobs:
            if j["source_job_id"] in seen:
                continue
            seen.add(j["source_job_id"])
            fields = {
                "Job Title": j["title"],
                "Company": [c["id"]],
                "Company Name": name,
                "Job URL": j["url"],
                "Location": j["location"],
                "Remote": j["remote"] or remote_from_location(j["location"]),
                "Department": j["department"],
                "Job Function": job_function(j["title"], j["department"]),
                "Seniority": seniority(j["title"]),
                "Employment Type": j["employment_type"],
                "Salary Range": j["salary"],
                "Date Posted": j["posted"],
                "Source": j["source"],
                "Source Job ID": j["source_job_id"],
                "Status": "Open",
                "Last Seen": TODAY,
            }
            fields = {k: v for k, v in fields.items() if v not in (None, "")}
            if j["source_job_id"] in existing:
                updates.append({"id": existing[j["source_job_id"]]["id"], "fields": fields})
            else:
                fields["First Seen"] = TODAY
                creates.append({"fields": fields})

    web_targets = []
    for c in active:
        f = c["fields"]
        name, ats, slug = f.get("Company Name", "").strip(), f.get("ATS"), (f.get("ATS Slug") or "").strip()
        page_url, pattern = f.get("Website Jobs URL"), (f.get("Website Link Pattern") or "").strip()
        if page_url and pattern:
            web_targets.append((c["id"], "links", page_url, pattern))
        if ats == "Scalis" and slug:
            web_targets.append((c["id"], "scalis", slug, None))
        fetch = FETCHERS.get(ats)
        if not fetch or not slug:
            continue
        try:
            jobs = fetch(slug)
        except Exception as e:  # one broken feed shouldn't stop the run
            errors.append(f"{name} ({ats}/{slug}): {e}")
            continue
        record(c, name, jobs, ats)

    if web_targets:
        by_id = {c["id"]: c for c in active}
        try:
            from websites import scrape_all
            results = scrape_all(web_targets)
        except Exception as e:
            results = {cid: e for cid, *_ in web_targets}
        for cid, kind, *_ in web_targets:
            c = by_id[cid]
            name = c["fields"].get("Company Name", "").strip()
            res = results.get(cid)
            if isinstance(res, Exception) or res is None:
                errors.append(f"{name} (website): {res}")
                continue
            label = "Scalis" if kind == "scalis" else "website"
            record(c, name, [j for j in res if j["source"] == ("scalis" if kind == "scalis" else "website")], label)

    active_ids = {c["id"] for c in active}
    closes = []
    for key, r in existing.items():
        f = r["fields"]
        if f.get("Manual") or f.get("Status") == "Closed" or key in seen:
            continue
        company = (f.get("Company") or [None])[0]
        source = key.split(":", 1)[0]
        # Close if that company's feed for this source loaded fine and the job is gone,
        # or if the company is no longer active.
        if (company, source) in fetched_ok or company not in active_ids:
            closes.append({"id": r["id"], "fields": {"Status": "Closed"}})

    write("POST", creates)
    write("PATCH", updates)
    write("PATCH", closes)

    print(f"\nNew: {len(creates)}  Updated: {len(updates)}  Closed: {len(closes)}"
          + ("  (dry run, nothing written)" if DRY_RUN else ""))
    export(companies)

    if errors:
        print("\nFeeds that failed:\n  " + "\n  ".join(errors))
        if len(errors) > len({cid for cid, _ in fetched_ok}):
            sys.exit(1)  # most feeds failing likely means a real problem; fail the run so it's noticed


def _domain(url):
    url = (url or "").strip().lower()
    for prefix in ("https://", "http://", "www."):
        if url.startswith(prefix):
            url = url[len(prefix):]
    return url.split("/")[0]


def export(companies):
    """Write the public feed the jobs page reads: open, visible jobs at active companies."""
    by_id = {c["id"]: c["fields"] for c in companies}
    fields = ["Job Title", "Company", "Company Name", "Job URL", "Location", "Remote",
              "Job Function", "Seniority", "Employment Type", "Salary Range",
              "Date Posted", "First Seen", "Status", "Hidden"]
    jobs = []
    for r in list_all(JOBS_TABLE, fields):
        f = r["fields"]
        company = by_id.get((f.get("Company") or [None])[0], {})
        if f.get("Status") != "Open" or f.get("Hidden") or company.get("Status") != "Active":
            continue
        if not f.get("Job Title") or not f.get("Job URL"):
            continue
        jobs.append({
            "title": f["Job Title"],
            "company": company.get("Company Name", f.get("Company Name", "")).strip(),
            "domain": _domain(company.get("Website")),
            "industry": company.get("Industry", ""),
            "url": f["Job URL"],
            "location": f.get("Location", ""),
            "remote": f.get("Remote", ""),
            "function": f.get("Job Function", "Other"),
            "seniority": f.get("Seniority", ""),
            "type": f.get("Employment Type", ""),
            "salary": f.get("Salary Range", ""),
            "posted": f.get("Date Posted") or f.get("First Seen") or "",
        })
    jobs.sort(key=lambda j: j["posted"], reverse=True)
    out = os.path.join(os.path.dirname(__file__), "..", "docs", "jobs.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as fh:
        json.dump({"updated": TODAY, "count": len(jobs), "jobs": jobs}, fh, indent=1, ensure_ascii=False)
    print(f"Exported {len(jobs)} jobs to docs/jobs.json")


if __name__ == "__main__":
    main()
