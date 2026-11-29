# oira-meetings

An archive of the Executive Order 12866 meetings OIRA holds with outside groups, from reginfo.gov, with each meeting's attendees and handouts, and the weekly "OIRA meetings" topic of the Federal Data Stories newsletter.

Unofficial; not affiliated with OMB, OIRA, GSA or reginfo.gov. It reads public pages only, slowly, with an honest User-Agent, and stops as soon as the site refuses or rate-limits it.

## Links

- Dataset: [huggingface.co/datasets/abigailhaddad/oira-eo12866-meetings](https://huggingface.co/datasets/abigailhaddad/oira-eo12866-meetings)
- SQLite download: [latest-data release](https://github.com/abigailhaddad/oira-meetings/releases/tag/latest-data)
- Newsletter topic and past editions: [data-stories.abigailhaddad.com/oira/](https://data-stories.abigailhaddad.com/oira/)
- How the email is made: [data-stories.abigailhaddad.com/oira/#how](https://data-stories.abigailhaddad.com/oira/#how)
- Sign up: [data-stories.abigailhaddad.com/#subscribe](https://data-stories.abigailhaddad.com/#subscribe)

## How it works

- Weekly refresh: [.github/workflows/refresh.yml](.github/workflows/refresh.yml) runs [scripts/refresh.py](scripts/refresh.py)
- Email: [.github/workflows/oira_digest.yml](.github/workflows/oira_digest.yml) runs [oira_digest/](oira_digest/)
- Email wording (topic name, subject, headings, every sentence): [oira_digest/text.yaml](oira_digest/text.yaml); the footer line comes from [topic-mail](https://github.com/abigailhaddad/topic-mail)
- OIRA's review queue in the email (rules arriving at and clearing review): reginfo.gov's EO 12866 review XML, read by [oira_digest/reviews.py](oira_digest/reviews.py)
- Agency names in the email: OIRA's own, from reginfo.gov's meeting search page, in [oira_digest/agencies.yaml](oira_digest/agencies.yaml) (refresh with [scripts/agency_names.py](scripts/agency_names.py))
- Columns: [docs/data_dictionary.md](docs/data_dictionary.md)
- Original backfill and its checks: [scripts/](scripts/), [FINDINGS.md](FINDINGS.md), [PROOF.md](PROOF.md)
- Operator notes: [HANDOFF.md](HANDOFF.md)

## Running locally

The refresh also needs `pdftotext` and `pdfinfo` (poppler). Its dry run rewrites the window's files in `data/`; run `git checkout data/` afterwards.

```bash
pip install -r requirements.txt -r requirements-digest.txt
python scripts/refresh.py --dry-run          # everything but the upload
python -m oira_digest.run --mode dry-run     # builds the email into out/, sends nothing
python -m pytest -q tests_digest
```

## License

Code: MIT ([LICENSE](LICENSE)). The meeting records and handouts are public documents from reginfo.gov.
