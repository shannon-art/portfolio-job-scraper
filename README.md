# Portfolio job scraper

Pulls open jobs from every active Matchstick portfolio company once a day and syncs them into the **Job Board** table in the Matchstick Portfolio Sandbox Airtable base. The public jobs page on the website reads from that table.

## How it works

1. Reads **Portfolio Companies**. Each company with Status = Active and an **ATS** + **ATS Slug** filled in is scraped.
2. Fetches that company's jobs from its ATS's public job feed (Greenhouse, Lever, Ashby, Rippling, Gem, Breezy, Workable).
3. Adds new jobs, refreshes existing ones, and marks jobs that disappeared as **Closed**.

Safety rules:
- Jobs with **Manual** ticked are never changed. Use this for companies that only post on LinkedIn.
- If a company's feed errors, its jobs are left as they were that day instead of being closed.
- Tick **Hidden** to keep a job off the public page without deleting it.

## Adding or fixing a company

In Portfolio Companies, set **ATS** and **ATS Slug**. The slug is the part of the job board URL after the domain:

| ATS | Example URL | Slug |
|---|---|---|
| Greenhouse | boards.greenhouse.io/**branch** | branch |
| Lever | jobs.lever.co/**fulcrumpro** | fulcrumpro |
| Ashby | jobs.ashbyhq.com/**greatsky** | greatsky |
| Rippling | ats.rippling.com/**cast-finance**/jobs | cast-finance |
| Gem | jobs.gem.com/**silkline** | silkline |
| Breezy | **localize**.breezy.hr | localize |
| Workable | apply.workable.com/**acme** | acme |

The next daily run picks it up.

## Running it

- **Schedule:** GitHub Actions runs it daily at 5 AM Central (`.github/workflows/scrape.yml`). To run it now, open the repo's **Actions** tab → *Scrape portfolio jobs* → **Run workflow**.
- **Secret needed:** an Airtable personal access token saved as the repo secret `AIRTABLE_TOKEN`, with `data.records:read`, `data.records:write` and `schema.bases:read` scopes on the sandbox base.
- **Locally:** `cd scraper && AIRTABLE_TOKEN=... python run.py` (add `--dry-run` to see what would change without writing).

No third-party packages are needed; it uses only the Python standard library.
