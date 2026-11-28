This weekly email lists meetings between OIRA (the Office of Information and Regulatory Affairs, part of OMB) and outside groups about rules under review, as newly posted on reginfo.gov.

- Data: [reginfo.gov's Executive Order 12866 meeting pages](https://www.reginfo.gov/public/do/eom12866Search), copied to a [Hugging Face dataset](https://huggingface.co/datasets/abigailhaddad/oira-eo12866-meetings) by [the refresh job](https://github.com/abigailhaddad/oira-meetings/blob/main/scripts/refresh.py)
- Selection: meetings new to the dataset since the last email, or whose status, handouts or attendees changed; federal and outside attendees are told apart by a fixed list ([oira_digest/facts.py](https://github.com/abigailhaddad/oira-meetings/blob/main/oira_digest/facts.py))
- Writing: code only ([oira_digest/render.py](https://github.com/abigailhaddad/oira-meetings/blob/main/oira_digest/render.py))
- Checks: the subject, headings and opening are checked before the email is drafted or sent ([oira_digest/render.py](https://github.com/abigailhaddad/oira-meetings/blob/main/oira_digest/render.py))
- Caveat: affiliations are free text typed by whoever filed the meeting, so the federal and outside split can be wrong for unusual abbreviations, and an abbreviation and a full name (NRDC, Natural Resources Defense Council) count as two organizations
- Caveat: the refresh re-reads only recent months, so a handout added later to an older meeting is missed
