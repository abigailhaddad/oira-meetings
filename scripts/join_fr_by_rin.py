"""Join OIRA EO 12866 meetings to Federal Register documents on the Regulation Identifier Number (RIN).

    python scripts/join_fr_by_rin.py --out out/meetings_fr_by_rin.parquet [--min-year 2025]

Reads meetings.parquet from this dataset and, from abigailhaddad/federal-register, only the columns
document_number, type, publication_date, title, regulation_id_numbers (column-pruned range reads, one file
per month). Writes one row per (meeting, FR document that lists the meeting's RIN) with `days_from_meeting`
(publication_date minus meeting date; negative = the document came out before the meeting).

What it does not do: it does not say a meeting caused anything. A RIN with no FR document in the months read
(a rule not yet published, or published before --min-year) simply has no rows; the printed counts give how many
meetings with a RIN matched. RINs are compared trimmed and upper-cased. The FR months read start at --min-year,
so an FR document published earlier than that is never matched.
"""
import argparse
import datetime as dt

import duckdb

HF = "https://huggingface.co/datasets/abigailhaddad"


def months(min_year, today):
    y, m = min_year, 1
    while (y, m) <= (today.year, today.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def build(meetings_path, fr_paths, out):
    con = duckdb.connect()
    con.execute("install httpfs; load httpfs")
    con.execute("create table fr(document_number varchar, type varchar, publication_date date, title varchar, rin varchar)")
    for p in fr_paths:
        con.execute(f"""insert into fr select document_number, type, cast(publication_date as date), title, upper(trim(unnest(regulation_id_numbers)))
                        from read_parquet('{p}')""")
    # meeting_datetime is text like '10/30/2026 02:00 PM'
    con.execute(f"""create table m as select meeting_id, upper(trim(rin)) as rin, agency, rule_title, stage,
                    strptime(meeting_datetime, '%m/%d/%Y %I:%M %p')::date as meeting_date
                    from read_parquet('{meetings_path}') where trim(coalesce(rin,'')) <> ''""")
    con.execute("""create table j as
                   select m.*, fr.document_number, fr.type as fr_type, fr.publication_date, fr.title as fr_title,
                          date_diff('day', m.meeting_date, fr.publication_date) as days_from_meeting
                   from m join fr using (rin)""")
    con.execute(f"copy j to '{out}' (format parquet)")
    n, nm, nr, nrm = con.execute("select count(*), count(distinct meeting_id), count(distinct rin), (select count(*) from m) from j").fetchone()
    return {"rows": n, "meetings_matched": nm, "rins_matched": nr, "meetings_total_with_rin": nrm}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--meetings", default=f"{HF}/oira-eo12866-meetings/resolve/main/data/meetings.parquet")
    ap.add_argument("--min-year", type=int, default=2025)
    a = ap.parse_args()
    paths = [f"{HF}/federal-register/resolve/main/data/year={y}/{y}-{m:02d}.parquet"
             for y, m in months(a.min_year, dt.date.today())]
    print(build(a.meetings, paths, a.out))


if __name__ == "__main__":
    main()
