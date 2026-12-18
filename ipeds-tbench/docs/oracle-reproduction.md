# Can each oracle be reproduced from the database?

Every `tests/expected.json` carries NCES's own query for the latest year under
`question.current_question_year` — `tableName`, `selectList`, `conditionClause`.
That is the authoritative population definition, and it never reaches the agent:
`tests/` is mounted only into the verifier container.

Translating those queries to Postgres and running them against `ipeds_source`
answers a question worth answering before a model ever sees a task: **is the
published figure reachable from the data we hand the agent?**

## Result

| | tasks |
|---|---|
| reproduced exactly | **25** |
| not runnable here | 20 |
| reproduced but wrong | **0** |

The 25 match to the digit, including one (`trend-06`) checked across all nine
of its years rather than just the latest.

The 20 are not failures. Their `tableName` names an NCES-side derived view -
`TG_View_*`, `TG_TABLE_*`, `TG_F_*`, `TG_HR_*` - or `C2024_BC`, which is a
combination of `C2024_B` and `C2024_C` that exists only on their side. The
underlying survey tables are present, so those tasks are almost certainly
answerable; the oracle's *own* query simply cannot be run verbatim.

## The population, which is where answers go wrong

Every one of the 45 oracles restricts the population the same way:

| predicate | in how many oracles |
|---|---|
| `PSET4FLG IN (1,3)` | **45 / 45** |
| `OBEREG <> 9` | 41 / 45 |
| `ACT IN ('A','N','R','M')` | 32 / 45 |
| `SECTOR <> 0` | 27 / 45 |
| `FIPS <= 56` | 4 / 45 |
| `DEGGRANT = 1` | 2 / 45 |

`PSET4FLG IN (1,3)` is universal, and it is the one an answer is most likely to
get wrong. `PSET4FLG = 1` is "Title IV, primarily postsecondary"; `3` is
"Title IV, **not** primarily postsecondary". Both are Title IV and both are
degree-granting, so both belong to a population the instruction describes as
"Title IV degree-granting institutions."

A run of `trend-06` on 2026-08-27 used `PSET4FLG = 1` and dropped a single
institution with 20 staff. That lifted the average salary by exactly $1 in eight
of nine years, and scored 0.111. The rate tasks survive the same mistake only
because rounding to one decimal absorbs it. This is a trap that whole-number
tasks spring and percentage tasks hide.

`OBEREG <> 9` and `STABBR NOT IN ('AS','FM','GU','MH','MP','PR','PW','VI')`
select the same institutions; either spelling of "excluding territories" works.

## Redoing this

`current_question_year` is SQL Server. Translating it needs: `ISNULL` ->
`COALESCE`, `decimal` -> `numeric`, `float` -> `double precision`, identifiers
upper-cased and double-quoted, and source names mapped to `ipeds_y<year>_<name>`
- where an academic span like `SFA2324` files under its *later* year, `2024`.
