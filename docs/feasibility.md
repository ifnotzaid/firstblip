# Feasibility check, 2026-12-24

Done before the pipeline was built, with one-off scripts that are not in this repo.

Question: do public job-board APIs carry enough software, data and AI jobs in Türkiye?

| | Jobs | Companies |
|---|---|---|
| Unique tech jobs in Türkiye, or remote and open to Türkiye | 382 | 151 |
| - read directly from employer job-board APIs | 173 | 71 |
| - other employer boards, seen through freehire.me | 209 | 80 |
| Posted in the last 90 days | 203 | 88 |
| Title is not senior / lead / manager | 220 | 112 |
| Text clearly accepts a new graduate (read by hand) | 12 | 11 |
| Possible: no years stated, or unclear (read by hand) | about 15 | |

The totals come from title and location rules, so treat them as approximate.
Company names were matched by simple rules; a few may be counted twice.

## Sources

- Direct, working: Lever, Greenhouse, Ashby, Workable, Teamtailor, Recruitee, Breezy, Personio, Pinpoint.
- freehire.me: documented public API, free for personal and non-commercial use. Showing its postings
  in a product needs a paid plan, so it is for private use and for finding boards only.
- Not called: SmartRecruiters (robots.txt disallows its API), LinkedIn, Kariyer.net.
- freehire also republishes LinkedIn and Kariyer.net posts. Those are excluded here.

## Coverage limit

freehire counts 1,015 LinkedIn and 515 Kariyer.net tech listings for Türkiye (not deduplicated, and
some are multi-country). This project does not see those unless the employer also uses a public board.

# Part 2: remote jobs, 2026-12-24

Question: how many remote jobs can someone living in Türkiye apply to? "Remote" alone does not count.
This part re-sorts the jobs above and adds worldwide and EMEA jobs, so do not add the two parts together.

| Group | Jobs | Companies | Title not senior | Clearly accepts a new graduate (read by hand) |
|---|---|---|---|---|
| On-site, hybrid, or work mode not stated, in Türkiye | 275 | 117 | 171 | 10 |
| Remote, clearly open to Türkiye | 488 | 201 | 328 | 6, from 4 companies |
| - of these, naming Türkiye in the location | 146 | 58 | 63 | |
| Remote, unclear | 736 | 448 | 532 | not counted; 65 are labelled junior |
| Remote, not open to Türkiye | 74 | 61 | 41 | |

- Labels come from rules that keep the posting line behind each label. In a hand check of 42
  random labels, the lines supported most of them, but some "not open" labels had only a weak line.
  This is not a measured accuracy.
- "Not open" is small because the search already aimed at Türkiye and worldwide jobs. It is not the
  share of all remote jobs that exclude Türkiye.
- "Unclear" is a floor: freehire lists 8,872 remote tech jobs on employer boards with no location, and
  only the 475 tagged junior, mid-level or intern were collected.
- 147 of the 488 were seen only on Himalayas. Some may be closed: a junior role it lists as open is
  missing from the employer's own board.
- One company, Canonical, has 67 of the 488.
- How they hire is rarely stated: 45 of the 488 mention contractor work and 9 an employer of record.

Extra sources: Himalayas and Jobicy both have free public APIs that allow showing jobs with credit and a
link back. Himalayas forbids passing its jobs on to other job boards.
