# Extraction check: rules-3

32 labeled postings, label status: draft.

| Field | Correct | Correct when the posting says it | Correct when it says nothing |
|---|---|---|---|
| years_min | 30/32 | 18/20 | 12/12 |
| level | 31/32 | 24/25 | 7/7 |
| geo | 30/32 | 30/32 | 0/0 |
| work_permit | 32/32 | 2/2 | 30/30 |
| hiring | 32/32 | 2/2 | 30/30 |
| languages | 32/32 | 13/13 | 19/19 |

## Mistakes

- years_min: Loop Games, Game Developer: said 1, should be 0
- years_min: World Business Lenders, LLC, Cyber Security Analyst: said None, should be 0
- level: Commencis (Commencis Teknoloji A.Ş.), Commencis Cloud Camp 2027: said unknown, should be early
- geo: Plata, Test: said remote_open, should be not_open
- geo: npv labs, Catch-All: AI Labs, Startups & Deeptech: said remote_open, should be remote_unclear

## Before tuning

The first version of the rules, on the same 32 postings: years 26, level 28, geo 26, work permit 30, hiring 30, languages 32.
The rules were then fixed using these mistakes, so the scores at the top are too optimistic.
A fair score needs new postings that were not used to fix the rules.
Skills are not scored yet.
