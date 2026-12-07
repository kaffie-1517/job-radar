# job-radar

A personal job radar for two people (Jasmeet and Anshika). It reads public job feeds from funded startups, filters them separately for each person, scores them, and writes one Markdown digest per run.

## What it reads

| Source | How | What it gives |
|---|---|---|
| YC companies that are hiring (batch 2019+) | yc-oss open data + each company's public YC jobs page | Title, location, min experience, visa, salary, skills |
| a16z speedrun portfolio (SR001–SR008) | speedrun.a16z.com/companies | Company names → job board found by name |
| Funding news (last 90 days) | TechCrunch, Crunchbase News, Tech.eu, Sifted, Inc42, Entrackr, YourStory, Silicon Canals, UKTN, EU-Startups via Google News, Hacker News | Newly funded companies → job board, or the "just raised" list |
| Boards from the kaffie vault | `config/sources.yaml` → `extra_boards` | Ashby / Greenhouse / Lever / Workable public APIs |
| Remote boards | RemoteOK, Remotive, Himalayas APIs; We Work Remotely RSS | Only kept if the company is on the funded list (others go to a short "funding not checked" section) |
| HN "Who is hiring?" | Algolia API | Founder posts from this month's thread |
| X | Grok `x_search` (needs `XAI_API_KEY`), once a day | Low-reach "we're hiring" posts from founders and team members |

Job boards are matched strictly: the board's company name or website must match, and a probed board with more than 150 openings is rejected (that's a bigger company with the same name).

## Filters (`config/profiles.yaml`)

Copy `config/profiles.example.yaml` to `config/profiles.yaml` (git-ignored, so your résumé summaries stay private) and fill it in.

- Shared: remote open to India / worldwide / APAC first; hybrid or on-site abroad only with visa sponsorship; no India on-site; no senior/staff/lead/manager titles; no non-software engineering roles.
- Jasmeet: any engineering role (infra is the pitch, not a filter), up to 3 years asked, full-time, internship or contract.
- Anshika: SDE/SWE, backend, full stack, AI/ML/LLM, founding, FDE; up to 2 years asked; internships, 2027 new grad and full-time.
- Every company with a match gets a GitHub check: OSS ★stars, active in the last 60 days, and a **first-mover** flag for repos under 2 years old with ≤10 contributors.

Edit the YAML to change any of this. Titles are regexes.

## Output

`digests/latest.md` (plus a timestamped copy and a JSON file with every match):

1. Jasmeet: new matches, best first (max 3 per company in the table)
2. Anshika: same
3. Both of you: companies with a good role for each, and abroad cities with visa roles for both
4. Just raised, not posting yet: cold-email targets
5. X: low-reach hiring posts
6. Other remote roles where funding isn't verified

Only roles not shown in an earlier digest appear (`state/seen.json`).

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # add XAI_API_KEY; optional GITHUB_TOKEN=$(gh auth token)
.venv/bin/python -m radar            # full run
.venv/bin/python -m radar --quick    # skip YC pages (fast)
.venv/bin/python -m radar --no-llm   # keyword scores only, no xAI spend
.venv/bin/python -m radar --x        # force the X search again today
.venv/bin/python -m radar --all      # ignore what earlier digests showed
```

## Repo check

Give it a YC company page, a company website or a GitHub link:

```bash
export GITHUB_TOKEN=$(gh auth token)
.venv/bin/python -m radar.audit https://www.ycombinator.com/companies/runanywhere
```

It finds their GitHub org, reads the full PR history of their busiest repos (up to 8), and reports per repo: outside contributors, how many got merged (ever and in 60 days), merges per week, the last outsider merge, stuck PRs, the top outsiders, and both of your own PRs. Each repo gets a lane: **first-mover** (active team, no outsiders yet: aim for 15–20 merged PRs, then reach out), early, spread thin, slow, crowded, closed door or dormant. The Mac app's **Repo check** tab runs the same thing and saves results for both of you. In Claude Code, the `repo-check` skill does it too.

## The app

- **Job Radar** (in `~/Applications`, Dock icon) opens http://localhost:8787 in its own Chrome window. It's served by `radar/serve.py`, which starts at login (`~/Library/LaunchAgents/com.jobradar.server.plist`). **Fetch now**, the live log, filters, Applied/Saved/Hide marks and **Repo check** all run here, on this Mac, for free.
- Automatic runs at 09:00 and 18:00: `com.jobradar.fetch.plist`. Logs: `~/Library/Logs/job-radar/`. Double-click `Fetch Job Radar.command` to run from Finder.
- Anshika's view is the shared Claude artifact (Job Radar, claude.ai/artifact/SBkF2eD3Ua4LirGdjFeT4B). The scheduled Claude task `job-radar-sync` (09:25 and 18:25) copies every new run there with `radar/export_sync.py`, and keeps marks, Claude ranks and résumé edits in step both ways with `radar/websync.py` (the newer edit wins). The artifact can't run code itself: Claude doesn't grant it full access on this account.
- The project lives in `~/job-radar` (with a link at `~/Documents/job-radar`) because macOS blocks background jobs from reading `~/Documents`.

## Schedule

`.github/workflows/radar.yml` runs at 09:00 and 18:00 IST, plus a **Run workflow** button (with a "force X search" option). It commits `digests/` and `state/` back to the repo. Add the `XAI_API_KEY` repository secret; `GITHUB_TOKEN` is provided by Actions.

## Cost

- Feeds, YC pages, GitHub: free.
- Grok scoring (`grok-4.20-0309-non-reasoning`, $1.25 / $2.50 per 1M tokens): new jobs only, 15 per call, capped at 240 per person per run. Usually a few cents a day.
- X search: $5 per 1,000 posts fetched + tokens, once a day. Set a monthly spend limit in the xAI console.

## Not built yet

- Email alerts from Wellfound, YC Work at a Startup, Hirist, Cutshort, Instahyre and LinkedIn, read from a Gmail label.
- Government visa-sponsor lists (UK, NL, IE, CA, US) as a "can sponsor" tag.
- More accelerator portfolios (Techstars, Antler, EF, 500, Seedcamp…): add names to `extra_companies` for now.

## Install on another Mac

`./scripts/make-share-zip.sh` makes `~/Desktop/Job Radar installer.zip` (code, config and the public YC cache: no `.env`, marks or results). On the other Mac, unzip it and double-click **Install Job Radar.command** (or run `./scripts/install.sh anshika`). It copies itself to `~/job-radar`, asks whose Mac it is (`RADAR_ME` in `.env`), installs Python packages, the server and the 09:00/18:00 runs, and the **Job Radar** app. Each Mac keeps its own results and marks; both show Jasmeet, Anshika and Both of you. Step-by-step instructions for the other Mac are in [SETUP.md](SETUP.md).
