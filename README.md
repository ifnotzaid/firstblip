# Firstblip

A daily radar for beginner tech jobs in Türkiye. The code and the command are called `job-radar`.

Every day, this project collects open software, data and AI jobs in Türkiye, plus remote jobs that accept people
living there. It works out what each job asks for and builds a page that shows the market for beginners.

The question behind it: how many of these jobs would really take a new graduate, and what do they ask for?

![The market page](docs/page.jpg)

## Run it

You need Docker.

```
docker compose up -d
```

The first run starts at once and takes a few minutes. Then open `site/index.html`. While Docker is on, it runs again
every day. To stop it: `docker compose stop`.

For a list ranked for one person, copy `config/profile.example.json` to `private/profile.json` and edit it.
The result is written to `private/matches.md`. The `private` folder is not in git.

### Optional: the AI extractor

Copy `.env.example` to `.env` and add a Gemini API key. Each run then reads up to 150 new postings with Gemini and
saves the answers next to the rules' answers. Only the public posting text is sent. Use a key from a project without
billing to stay on the free tier, where Google may use the text to improve its products.

- Posting text is untrusted, so the model can only fill fixed fields.
- An answer for years, level, work mode, permit or hiring counts only if its quote is really in the posting. Skills and
  languages must come from a fixed list, but have no quote check.
- When the free limit is reached, the step stops and continues at the next run.

`uv run job-radar evaluate` scores the rules. Add `--ai` to score Gemini (with `GEMINI_API_KEY` set). The AI has not been
scored yet.

For development:

```
docker compose up -d db
uv sync
uv run pytest
uv run job-radar run
```

## How it works

1. **Collect.** `sources.py` reads public job board APIs. Each source has its own small set of workers and pauses.
2. **Clean.** `rules.py` keeps tech jobs and labels each one: in Türkiye, remote and open to Türkiye, or remote and
   not clear. Each label keeps the line from the posting that supports it.
3. **Store.** `pipeline.py` writes to PostgreSQL. Raw data and clean data are in separate tables.
4. **Extract.** `extract.py` finds years of experience, level, skills, languages, work permit rules and how they hire.
   "Not stated" is a valid answer. Each text is processed once per rule version.
5. **Show.** `page.py` builds one static page. `match.py` writes the private ranked list.

### What keeps the data honest

- Running twice does not create duplicates. A lock stops two runs from overlapping.
- Each board is saved in one transaction. A failed board is logged, and its jobs stay open.
- If a board suddenly loses most of its jobs, the run waits one more day before closing them.
- Search sources never list everything, so a missing job there is closed only after 7 days.
- Every open, change, close and reopen is saved as an event.
- Six checks run after each collection. If one fails, the run is marked as a warning.
- A job from a job site is left off the page when the employer's own board no longer has it.

## Choices

- **PostgreSQL, not SQLite.** It has JSON columns for the raw data and locks that stop two runs from overlapping, and
  it is a common choice for this kind of work. SQLite would also work at this size.
- **A loop in a container, not Airflow.** There is one job per day. The loop checks the last good run in the database,
  so a laptop that was off catches up.
- **Rules first, then a language model.** Rules are free and easy to test, so the page uses them. Gemini fills the same
  strict schema in the background, and will replace the rules only if it scores better on checked labels.
- **A static page.** The data changes once a day, so there is no server to run or attack.

## Accuracy

The rules were compared with 32 labeled postings. The labels are a draft that still needs a second check, and the rules
were tuned on the same postings, so real accuracy is lower. See [eval/report.md](eval/report.md).
The posting texts are not in the repo, because they belong to the employers.

## Limits

- This is a sample, not the whole market. LinkedIn and Kariyer.net do not allow this kind of reading, so many Turkish
  jobs are missing. The boards in `config/boards.json` lean toward startups, games and international companies.
- Remote jobs are often listed for the whole world by a few large employers. Skills are counted once per company for
  this reason.
- The page shows a trend only after 14 days of data.
- Work permit rules are copied from the posting. This is not legal advice.

## Sources

Public boards on Lever, Greenhouse, Ashby, Workable, Recruitee, Teamtailor and Breezy, plus
[Himalayas](https://himalayas.app) and [Jobicy](https://jobicy.com), which allow display with credit and a link.
[freehire](https://freehire.me) allows personal use only, so its jobs go to the private list and never to the page.

The page uses the [Archivo](https://github.com/Omnibus-Type/Archivo) font (SIL Open Font License).
