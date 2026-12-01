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


def test_a_scheduled_dispatch_acts_as_the_scheduled_run():
    # The newsletter-cron Worker (abigailhaddad/topic-mail cron-trigger/) starts the Thursday fallback with a dispatch,
    # scheduled: true, because GitHub's schedule fired hours late or not at all. send-mode gives it an automatic run's
    # arguments (--scheduled, send with SEND_ENABLED "true") and notify treats it as a real run.
    assert WF[True]["workflow_dispatch"]["inputs"]["scheduled"] == {
        "description": "Act as the scheduled run (used by the newsletter-cron Worker)", "type": "boolean", "default": False}
    assert STEP["with"]["scheduled"] == "${{ inputs.scheduled }}"
    assert NOTIFY["with"]["scheduled"] == "${{ inputs.scheduled == true }}"
    root = Path(__file__).resolve().parents[1] / ".github" / "workflows"
    text = (root / "oira_digest.yml").read_text()
    # the only event test: a failed refresh's workflow_run does nothing; a dispatch always runs
    assert text.count("event_name") == 1 and "github.event_name != 'workflow_run'" in text
    refresh = (root / "refresh.yml").read_text()   # no inputs: a dispatched refresh is the scheduled one
    assert "event_name" not in refresh and "inputs." not in refresh
    # only the Worker schedules: no GitHub schedule on either workflow
    assert set(WF[True]) == {"workflow_run", "workflow_dispatch"}
    assert set(yaml.safe_load(refresh)[True]) == {"workflow_dispatch"}
