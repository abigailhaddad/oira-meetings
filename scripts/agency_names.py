"""Write oira_digest/agencies.yaml: OIRA's own name for each agency code, read from the agency and subagency
pickers on reginfo.gov's EO 12866 meeting search page (the JavaScript arrays that fill them).

    python scripts/agency_names.py            # one request; rewrites oira_digest/agencies.yaml

The meeting data's agency column is "<code>-<acronym>" (e.g. 0651-DOC/PTO); the email looks the code up here.
A subagency is stored with its parent, because some names repeat under different parents ("Office of the
Secretary" is under Agriculture, Homeland Security, Transportation and HUD).
"""
import datetime as dt
import re
import sys
from pathlib import Path

import requests
import yaml

URL = "https://www.reginfo.gov/public/do/eom12866Search"
UA = "abigailhaddad-research (github.com/abigailhaddad)"
OUT = Path(__file__).resolve().parents[1] / "oira_digest" / "agencies.yaml"
OPTION = re.compile(r'(agencyArray\[agencyIndex\]|subAgencyArray\[agencyIndex\]\[subAgencyIndex\+\+\]) = '
                    r'new Option\("((?:[^"\\]|\\.)*)", "(\d*)"\)')


def parse(html: str) -> dict:
    out, parent = {}, None
    for kind, name, code in OPTION.findall(html):
        if not code or code == "0000":   # the blank choice and "All"
            continue
        if kind.startswith("agency"):
            parent = name
            out[code] = {"name": name}
        else:
            out[code] = {"name": name, "parent": parent}
    return out


def main() -> int:
    r = requests.get(URL, headers={"User-Agent": UA}, timeout=60)
    r.raise_for_status()
    names = parse(r.text)
    if len(names) < 100:
        sys.exit(f"only {len(names)} agencies parsed from {URL}; page changed? nothing written")
    head = (f"# OIRA's name for each agency code, from the agency pickers on {URL}\n"
            f"# (fetched {dt.date.today().isoformat()} by scripts/agency_names.py; rerun it to refresh). Reader-facing words:\n"
            "# the email names a rule's agency with these (forms in text.yaml: agency_top, agency_sub, agency_*_short).\n")
    OUT.write_text(head + yaml.safe_dump(names, sort_keys=True, allow_unicode=True, width=200), encoding="utf-8")
    print(f"{len(names)} agencies -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
