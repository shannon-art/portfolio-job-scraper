"""Scrapers for companies that post jobs on their own websites instead of a standard ATS.

These load the page in a real (headless) browser, so they also work on sites that
build their job list with JavaScript. They are inherently more fragile than ATS
feeds: if a company redesigns its careers page, its jobs may stop appearing until
the link pattern in Airtable is updated.
"""
import re
from urllib.parse import urlsplit, urlunsplit

from sources import job

GENERIC = re.compile(
    r"^(learn more|apply( now| here)?|view( job| role| details| position| full job description)?|read more|"
    r"details|see (role|job|more)|open|(view )?more info|→|›|>)$", re.I)
EMOJI = re.compile(r"^[^\w(]+", re.UNICODE)


def _clean(line):
    return EMOJI.sub("", line).strip(" -–—|·•\t")


def _key(url):
    """Stable ID for a job URL: drop query strings and fragments."""
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc.lower(), p.path.rstrip("/"), "", ""))


def links(page, url, pattern):
    """Collect every link on `url` whose address matches the regex `pattern`."""
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:
        pass
    page.wait_for_timeout(2000)
    # Read each link's text block by block (leaf elements), so a title and a
    # location in separate elements don't run together.
    anchors = page.eval_on_selector_all("a[href]", """els => els.map(a => {
        const parts = [];
        const walk = n => {
            for (const c of n.childNodes) {
                if (c.nodeType === 3) { const t = c.textContent.trim(); if (t) parts.push(t); }
                else if (c.nodeType === 1 && getComputedStyle(c).display !== 'none') walk(c);
            }
        };
        walk(a);
        return {href: a.href, text: parts.join('\\n')};
    })""")
    rx = re.compile(pattern, re.I)
    found = {}
    for a in anchors:
        href = a["href"]
        if not rx.search(href) or _key(href) == _key(url):
            continue
        lines = [_clean(l) for l in a["text"].split("\n")]
        lines = [l for l in lines if l and not GENERIC.match(l)]
        if not lines:
            found.setdefault(_key(href), {"href": href, "lines": []})
            continue
        current = found.get(_key(href))
        if not current or len(" ".join(lines)) > len(" ".join(current["lines"])):
            found[_key(href)] = {"href": href, "lines": lines}

    host = urlsplit(url).netloc.lower().removeprefix("www.")
    out = []
    for key, f in found.items():
        lines = f["lines"]
        if not lines:  # only generic link text: fall back to the URL slug
            slug = urlsplit(f["href"]).path.rstrip("/").split("/")[-1]
            slug = re.sub(r"-?[0-9a-f]{32}$", "", slug)
            lines = [slug.replace("-", " ").strip().title()]
        title = lines[0]
        location = " · ".join(lines[1:3]) if len(lines) > 1 else ""
        if len(location) > 120:
            location = ""
        out.append(job("website", host, urlsplit(key).path, title, f["href"], location))
    return out


def scrape_all(targets):
    """targets: list of (company_record, kind, arg1, arg2). Returns {company_id: jobs or Exception}."""
    results = {}
    if not targets:
        return results
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 portfolio-job-board"))
        for company_id, kind, a, b in targets:
            page = ctx.new_page()
            try:
                jobs = links(page, a, b)
                results.setdefault(company_id, []).extend(jobs)
            except Exception as e:
                results[company_id] = e
            finally:
                page.close()
        browser.close()
    return results
