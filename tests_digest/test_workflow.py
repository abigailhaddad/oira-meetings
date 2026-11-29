"""The email step is topic-mail's send-mode action (automatic runs add --scheduled), and the notify job is
topic-mail's notify workflow: it opens an issue when a real run fails or is cancelled; dry-run and example dispatches
are tests and open none."""
from pathlib import Path

import yaml

WF = yaml.safe_load((Path(__file__).resolve().parents[1] / ".github" / "workflows" / "oira_digest.yml").read_text())
NOTIFY = WF["jobs"]["notify"]
STEP = next(s for s in WF["jobs"]["digest"]["steps"] if s.get("name") == "Build the email")


def test_email_step_uses_send_mode_with_scheduled_args():
    assert STEP["uses"].startswith("abigailhaddad/topic-mail/.github/actions/send-mode@")
    w = STEP["with"]
    assert w["scheduled-args"] == "--scheduled"
    assert "default-mode" not in w   # manual runs default to dry-run, the action's default
    assert w["example"] == "${{ inputs.example }}" and w["mode"] == "${{ inputs.mode }}"
    assert w["send-enabled"] == "${{ vars.SEND_ENABLED }}"
    assert "${{" not in w["run"]   # inputs reach the command through env, not pasted into the script
    assert STEP["env"]["WEEK"] == "${{ inputs.week }}" and '"$@"' in w["run"]


def test_notify_job_calls_topic_mail_with_only_issue_permission():
    assert NOTIFY["uses"].startswith("abigailhaddad/topic-mail/.github/workflows/notify.yml@")
    assert NOTIFY["needs"] == "digest" and NOTIFY["if"] == "always()"
    assert NOTIFY["permissions"] == {"issues": "write"}
    assert WF["permissions"]["contents"] == "write"          # the workflow's own permissions are unchanged
    w = NOTIFY["with"]
    assert w["result"] == "${{ needs.digest.result }}"
    assert w["title"] == "OIRA meetings email run failed"
    assert w["example"] == "${{ inputs.example == true }}" and w["mode"] == "${{ inputs.mode || '' }}"
    assert w["show_event"] is True
