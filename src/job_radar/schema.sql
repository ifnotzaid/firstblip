-- Raw data and cleaned data live in separate tables. Every statement is safe to run again.

create table if not exists runs (
    id          bigint generated always as identity primary key,
    started_at  timestamptz not null default now(),
    finished_at timestamptz,
    status      text not null default 'running' check (status in ('running', 'ok', 'warning', 'failed'))
);

create table if not exists boards (
    source      text not null,
    slug        text not null,
    company     text,
    company_key text,
    is_direct   boolean not null default true,
    title_keys  text[],       -- every title on the board at the last good read
    read_at     timestamptz,
    primary key (source, slug)
);

-- One row per board per run, so a failed source is visible later.
create table if not exists board_runs (
    run_id  bigint not null references runs (id) on delete cascade,
    source  text not null,
    slug    text not null,
    status  text not null check (status in ('ok', 'failed', 'suspicious')),
    listed  integer not null default 0,
    kept    integer not null default 0,
    error   text,
    primary key (run_id, source, slug)
);

-- Exactly what the source sent. A new row is added only when the posting changes.
create table if not exists raw_postings (
    id           bigint generated always as identity primary key,
    source       text not null,
    slug         text not null,
    external_id  text not null,
    content_hash text not null,
    payload      jsonb not null,
    fetched_at   timestamptz not null default now(),
    unique (source, slug, external_id, content_hash)
);

create table if not exists jobs (
    id           bigint generated always as identity primary key,
    source       text not null,
    slug         text not null,
    external_id  text not null,
    content_hash text not null,
    company      text not null,
    company_key  text not null,
    title        text not null,
    title_key    text not null,
    location     text not null,
    url          text not null,
    posted_on    date,
    expires_on   date,
    description  text not null,
    is_remote    boolean not null,
    geo          text not null check (geo in ('in_turkiye', 'remote_open', 'remote_unclear')),
    geo_evidence text not null,
    is_public    boolean not null,
    is_direct    boolean not null,
    first_seen   timestamptz not null default now(),
    last_seen    timestamptz not null default now(),
    closed_at    timestamptz,
    unique (source, slug, external_id),
    check (closed_at is null or closed_at >= first_seen)
);
create index if not exists jobs_open_key on jobs (company_key, title_key) where closed_at is null;

create table if not exists job_events (
    id     bigint generated always as identity primary key,
    job_id bigint not null references jobs (id) on delete cascade,
    run_id bigint not null references runs (id) on delete cascade,
    event  text not null check (event in ('opened', 'changed', 'closed', 'reopened')),
    at     timestamptz not null default now(),
    unique (job_id, run_id, event)
);

-- Cache: one result per posting text and extractor version.
create table if not exists extractions (
    content_hash text not null,
    extractor    text not null,
    result       jsonb not null,
    created_at   timestamptz not null default now(),
    primary key (content_hash, extractor)
);

create table if not exists quality_checks (
    run_id bigint not null references runs (id) on delete cascade,
    name   text not null,
    passed boolean not null,
    detail text not null,
    primary key (run_id, name)
);

-- The same job can appear on several sources. Keep one row and prefer the employer's own board.
create or replace view unique_jobs as
select distinct on (company_key, title_key)
    j.*,
    case
        when j.is_direct then 'listed'
        when exists (select 1 from boards b where b.is_direct and b.company_key = j.company_key
                     and j.title_key = any (b.title_keys)) then 'listed'
        when exists (select 1 from boards b where b.is_direct and b.company_key = j.company_key
                     and b.read_at > now() - interval '3 days') then 'missing'
        else 'unknown'
    end as employer_page
from jobs j
where j.closed_at is null
order by company_key, title_key, is_direct desc, is_public desc, posted_on desc nulls last, id;

-- Only sources that allow public display. Private sources never reach the page.
create or replace view public_jobs as
select distinct on (company_key, title_key)
    j.*,
    case
        when j.is_direct then 'listed'
        when exists (select 1 from boards b where b.is_direct and b.company_key = j.company_key
                     and j.title_key = any (b.title_keys)) then 'listed'
        when exists (select 1 from boards b where b.is_direct and b.company_key = j.company_key
                     and b.read_at > now() - interval '3 days') then 'missing'
        else 'unknown'
    end as employer_page
from jobs j
where j.closed_at is null and j.is_public
order by company_key, title_key, is_direct desc, posted_on desc nulls last, id;
