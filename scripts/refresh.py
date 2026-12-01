"""Weekly refresh: re-read the last three months from reginfo.gov, list every older month and re-read any that gained
a meeting, merge into the Hugging Face dataset, upload.

    python scripts/refresh.py            # needs HF_TOKEN
    python scripts/refresh.py --dry-run  # everything except the upload

Hugging Face is the state. The full re-read covers the two previous months plus this month through today, because a
meeting can be rescheduled or get handouts after it is first listed, or be listed weeks after it took place. Every
older month back to START is only listed (one or two requests): if the site lists a meeting id we don't hold, that
month is re-read in full too. (Widened 2026-12-01 from the previous month plus this one, under which a meeting
reginfo.gov listed more than a month after its date was never picked up. On 2026-12-01 every month from 2025-01-20
through October 2026 listed exactly the ids we hold, so none had been added late since the Nov 8 backfill; the
longest posting lag the four weekly refreshes saw was 12 days.) A handout added to a meeting in an older month, with
no new meeting in that month, is still missed. New data wins by meeting_id and document_id; rows outside what was
re-read, and rows the site no longer lists, are kept. The run stops without uploading if a month fails, if the site
returns nothing for a month that had meetings, or if it would shrink the dataset.
"""
import calendar, csv, datetime, glob, hashlib, json, os, subprocess, sys, time
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
REPO = "abigailhaddad/oira-eo12866-meetings"
B = f"https://huggingface.co/datasets/{REPO}/resolve/main/data/"


START = datetime.date(2025, 1, 20)   # the dataset's first day (scripts/card.py START, run_backfill.py)
FULL_MONTHS = 3                      # months re-read in full every week: this one and the two before it


def _month(y, m, today):
    """(tag, start, end) for one month: from START in START's month, through today in today's month."""
    first = max(datetime.date(y, m, 1), START)
    end = today if (y, m) == (today.year, today.month) else datetime.date(y, m, calendar.monthrange(y, m)[1])
    return (f"{y}-{m:02d}", first.strftime("%m/%d/%Y"), end.strftime("%m/%d/%Y"))


def window(today, n=FULL_MONTHS):
    """The n months re-read in full, oldest first, the last through today."""
    out, y, m = [], today.year, today.month
    for _ in range(n):
        if (y, m) >= (START.year, START.month):          # nothing before the dataset's first day
            out.append(_month(y, m, today))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


def listed_only(today, n=FULL_MONTHS):
    """Every month from START up to the full window, oldest first: listed each week, re-read only if it gained a meeting."""
    first_full = window(today, n)[0][0]
    out, y, m = [], START.year, START.month
    while f"{y}-{m:02d}" < first_full:
        out.append(_month(y, m, today))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def gained(listing, held_ids):
    """Meeting ids the site's listing (a <month>_search.json) has that we don't hold, sorted."""
    site = {r["meeting_id"] for r in listing.get("rows_viewall") or []}
    return sorted(site - set(held_ids))


def merge_by_key(old, new, key):
    """New rows win by key; rows only in old are kept."""
    kept = old[~old[key].isin(set(new[key]))]
    return pd.concat([new, kept], ignore_index=True)


def merge_attendees(old, new, new_meeting_ids):
    """Attendees have no key of their own: replace every row of each meeting the new run covered."""
    kept = old[~old["meeting_id"].isin(set(new_meeting_ids))]
    return pd.concat([new, kept], ignore_index=True)


def _transient(e):
    """A rate limit, a server error, or a dropped connection: worth another try."""
    status = getattr(getattr(e, "response", None), "status_code", None)
    if status is not None:
        return status in (408, 429, 500, 502, 503, 504)
    return isinstance(e, (ConnectionError, TimeoutError)) or any(
        c.__name__ in ("TransportError", "ConnectionError", "Timeout") for c in type(e).__mro__)


def hf_retry(fn, *args, tries=4, wait=10, **kwargs):
    """fn(*args, **kwargs), tried up to `tries` times on transient errors (wait, 2*wait, 4*wait seconds apart).
    huggingface_hub retries its file uploads but not the final commit call itself."""
    for attempt in range(tries):
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            if attempt == tries - 1 or not _transient(e):
                raise
            print(f"Hugging Face: {e} (try {attempt + 1} of {tries}); retrying", flush=True)
            time.sleep(wait * 2 ** attempt)


def run(args):
    r = subprocess.run([sys.executable] + args, cwd=SCRIPTS)
    if r.returncode != 0:
        sys.exit(f"step failed: {args[:2]} (exit {r.returncode}); nothing uploaded")


def load_month(tag, kind):
    df = pd.read_csv(os.path.join(ROOT, "data", f"{tag}_{kind}.csv"), dtype=str, keep_default_na=False)
    df.insert(0, "month", tag)
    return df


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main():
    dry = "--dry-run" in sys.argv
    only = sys.argv[sys.argv.index("--months") + 1].split(",") if "--months" in sys.argv else None
    today = datetime.date.today()
    old_m = pd.read_parquet(B + "meetings.parquet")
    old_a = pd.read_parquet(B + "attendees.parquet")
    old_d = pd.read_parquet(B + "documents.parquet")

    new_m, new_a, new_d = [], [], []
    plan = [(t, s, e, False) for t, s, e in listed_only(today)] + [(t, s, e, True) for t, s, e in window(today)]
    reread_old = []
    for tag, start, end, full in plan:
        if only and tag not in only:
            continue
        for f in glob.glob(os.path.join(ROOT, "data", f"{tag}_*")):
            os.remove(f)  # never merge a stale file from an earlier run
        run(["01_list_month.py", start, end, tag, "nopage"])
        listing = json.load(open(os.path.join(ROOT, "data", f"{tag}_search.json")))
        banner = listing["found_banner"]
        had = int((old_m["month"] == tag).sum())
        if banner == 0 and had > 0:
            sys.exit(f"{tag}: site says 0 meetings but we hold {had}; nothing uploaded")
        if banner == 0:
            continue
        if not full:
            new_ids = gained(listing, old_m["meeting_id"].astype(str))
            listed = len({r["meeting_id"] for r in listing.get("rows_viewall") or []})
            if not new_ids and listed == banner:
                continue
            # a meeting we don't hold, or a listing short of the banner (the full read below checks the banner)
            print(f"{tag}: the site lists {len(new_ids)} meeting(s) we don't hold ({', '.join(new_ids[:10])}), "
                  f"{listed} of {banner} in its listing; re-reading the month", flush=True)
            reread_old.append(tag)
        run(["02_fetch_meetings.py", tag])
        mj = json.load(open(os.path.join(ROOT, "data", f"{tag}_meetings.json")))
        if mj["fetch_failures"]:
            sys.exit(f"{tag}: meeting page failures {mj['fetch_failures'][:5]}; nothing uploaded")
        run(["13_add_requestor_client.py"])  # re-reads the saved HTML; adds requestor_client to this month's CSV
        run(["03_download_docs.py", tag])
        run(["-I", "05_extract_text.py", tag])
        m = load_month(tag, "meetings")
        if len(m) != banner:
            sys.exit(f"{tag}: {len(m)} meetings collected but the site banner says {banner}; nothing uploaded")
        new_m.append(m)
        new_a.append(load_month(tag, "attendees"))
        listed, man = load_month(tag, "documents_listed"), load_month(tag, "document_manifest")
        new_d.append(man.merge(listed[["document_id", "title"]], on="document_id", how="left"))

    if not new_m:
        print("nothing new in the window")
        return
    nm, na, nd = (pd.concat(x, ignore_index=True) for x in (new_m, new_a, new_d))
    ops = []  # (path in repo, local path)
    hp, tp = [], []
    old_sha = dict(zip(old_d["document_id"], old_d["sha256"]))
    for r in nd.itertuples():
        src = os.path.join(ROOT, "downloads", r.month, f"{r.document_id}.bin")
        ext = os.path.splitext(r.file_name or "")[1].lower()[:6] or ".bin"
        rel = f"handouts/{r.month}/{r.document_id}{ext}"
        if not os.path.exists(src):
            sys.exit(f"document {r.document_id}: no downloaded file; nothing uploaded")
        if sha(src) != r.sha256:
            sys.exit(f"document {r.document_id}: hash differs from manifest; nothing uploaded")
        hp.append(rel)
        t = os.path.join(ROOT, "downloads", f"{r.month}_text", f"{r.document_id}.txt")
        trel = f"text/{r.month}/{r.document_id}.txt" if r.text_extracted == "yes" and os.path.exists(t) else ""
        tp.append(trel)
        if old_sha.get(r.document_id) != r.sha256:
            ops.append((rel, src))
            if trel:
                ops.append((trel, t))
    nd["handout_path"], nd["text_path"] = hp, tp

    meetings = merge_by_key(old_m, nm, "meeting_id")
    attendees = merge_attendees(old_a, na, nm["meeting_id"])
    docs = merge_by_key(old_d, nd, "document_id")
    if len(meetings) < len(old_m) or len(docs) < len(old_d):
        sys.exit("would shrink the dataset; nothing uploaded")
    assert meetings["meeting_id"].is_unique and docs["document_id"].is_unique
    added_m = len(set(nm["meeting_id"]) - set(old_m["meeting_id"]))
    common = [c for c in nm.columns if c in old_m.columns and c not in ("month", "meeting_id")]
    ex = nm[nm["meeting_id"].isin(set(old_m["meeting_id"]))].set_index("meeting_id")[common]
    was = old_m.set_index("meeting_id").loc[ex.index, common]
    changed_m = int((ex.astype(str) != was.astype(str)).any(axis=1).sum())
    assert list(nm.columns) == list(old_m.columns), (list(nm.columns), list(old_m.columns))
    summary = dict(as_of=today.isoformat(), meetings=len(meetings), added_meetings=added_m,
                   changed_meetings=changed_m, documents=len(docs), new_files=len(ops),
                   older_months_reread=reread_old)
    print(summary)
    os.makedirs(os.path.join(ROOT, "out"), exist_ok=True)
    for name, df in (("meetings", meetings), ("attendees", attendees), ("documents", docs)):
        df.to_parquet(os.path.join(ROOT, "out", f"{name}.parquet"), index=False)
    import card, data_docs
    # Data dictionary from the out/*.parquet files just written and docs/tables.toml; stops if the columns no
    # longer match the descriptions.
    dictionary = data_docs.markdown(os.path.join(ROOT, "out"), level=2, source="the files in this dataset", flat=True)
    card_path = os.path.join(ROOT, "out", "README.md")
    with open(card_path, "w") as f:
        f.write(card.render(meetings, attendees, docs, today.isoformat(), dictionary))
    if dry:
        print("dry run: nothing uploaded")
        return
    if added_m == 0 and changed_m == 0 and not ops:
        print("no change; nothing uploaded")
        return
    from huggingface_hub import CommitOperationAdd, HfApi
    adds = [CommitOperationAdd(path_in_repo=f"data/{n}.parquet", path_or_fileobj=os.path.join(ROOT, "out", f"{n}.parquet"))
            for n in ("meetings", "attendees", "documents")]
    adds += [CommitOperationAdd(path_in_repo=rel, path_or_fileobj=src) for rel, src in ops]
    adds.append(CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=card_path))
    hf_retry(HfApi().create_commit, repo_id=REPO, repo_type="dataset", operations=adds,
                          commit_message=f"Refresh {today}: +{added_m} meetings, {changed_m} changed, {len(ops)} files")


if __name__ == "__main__":
    main()
