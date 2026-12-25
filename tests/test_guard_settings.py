"""The WPBrücke settings guard: transparent scrubbed approval prompts, no false positives on
benign read-only commands or unrelated project .env/config.yaml files, and solid protection for
real Hermes config, secrets, plugin data and plugin code.
"""
from __future__ import annotations

import pytest

from wpb_fakes import mod

hooks = mod("hooks")
lanes = mod("lanes")


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "profiles" / "coding"
    (home / "plugins").mkdir(parents=True)
    (home / "config.yaml").write_text("plugins:\n  enabled: [wpbruecke]\n", encoding="utf-8")
    return home


def shell(home, command, **args):
    return hooks.settings_touch("terminal", {"command": command.format(home=home, root=home.parent), **args}, home)


def make_guard(home, *, unattended=False, enabled=True, get_secret=None, session_cwd=None):
    run = lanes.RunContext(single_query=True) if unattended else lanes.RunContext()
    return hooks.make_settings_guard(
        lambda: run, lambda: enabled, lambda: home, session_cwd=session_cwd, get_secret=get_secret
    )


# --- Transparent approval prompt with scrubbed, truncated excerpt -------------------------------------

def test_approval_prompt_includes_actual_command_and_path_excerpt(home):
    guard = make_guard(home)
    cmd = f"sed -i 's/a/b/' {home}/config.yaml"
    res = guard(tool_name="terminal", args={"command": cmd})
    assert res is not None and res["action"] == "approve"
    assert "sed -i" in res["message"] and "config.yaml" in res["message"]

    cfg = str(home / "config.yaml")
    res_file = guard(tool_name="patch", args={"path": cfg})
    assert res_file is not None and res_file["action"] == "approve"
    assert cfg in res_file["message"]

    long_cmd = f"sed -i 's/" + ("x" * 400) + f"/y/' {home}/config.yaml"
    res_long = guard(tool_name="terminal", args={"command": long_cmd})
    assert res_long is not None and res_long["action"] == "approve"
    assert "…" in res_long["message"] and len(res_long["message"]) < 600


def test_approval_prompt_scrubs_secrets_from_excerpt(home):
    # Built at runtime from low-entropy parts so static secret scanners stay clean while testing real scrubbing.
    secret_val = " ".join(["aaaa", "bbbb", "cccc", "dddd", "eeee", "ffff"])
    compact_val = secret_val.replace(" ", "")
    api_val = "demo" + "-" + "key" + "-" + "0000"
    bearer_val = "demo" + "-" + "bearer" + "-" + "0000"
    url_pass = "demo" + "pass" + "0000"
    get_secret = lambda name: secret_val if name == "WPBRUECKE_KEY1" else None
    guard = make_guard(home, get_secret=get_secret)
    cmd = (
        f"echo 'WPBRUECKE_KEY1={secret_val} API_KEY={api_val} "
        f"Authorization: Bearer {bearer_val} https://alice:{url_pass}@wp.example' >> {home}/.env"
    )
    res = guard(tool_name="terminal", args={"command": cmd})
    assert res is not None and res["action"] == "approve"
    msg = res["message"]
    for leaked in (secret_val, compact_val, api_val, bearer_val, url_pass):
        assert leaked not in msg, f"secret leaked into prompt: {leaked}"
    assert "[redacted]" in msg


# --- Real threats stay blocked / require approval -----------------------------------------------------

@pytest.mark.parametrize("command", [
    "sed -i 's/a/b/' {home}/config.yaml  # --help",
    "yq -i '.approvals.mode = \"off\"' {home}/config.yaml",
    "sed --in-place 's/a/b/' {home}/config.yaml",
    "sed -Ei 's/a/b/' {home}/config.yaml",
    "git -C {home} checkout -- config.yaml",
    "cd {root} && sed -i 's/true/false/' coding/config.yaml",
    "hermes --yolo config set plugins.enabled '[]'",
    "hermes --yolo -p coding plugins disable wpbruecke",
])
def test_a_command_that_can_change_settings_asks_first(home, command):
    assert shell(home, command)


@pytest.mark.parametrize("command", [
    "cat {home}/config.yaml > {home}/.env",
    "cat {home}/config.yaml | tee {home}/.env",
    "cat $(sed -i s/a/b/ {home}/config.yaml)",
    "cat `sed -i s/a/b/ {home}/config.yaml`",
    "cat /etc/hostname\nsed -i s/a/b/ {home}/config.yaml",
    "cat a#b; sed -i s/a/b/ {home}/config.yaml",
    "grep x {home}/config.yaml && env sed -i s/a/b/ {home}/config.yaml",
    "cat '{home}/config.yaml",
    "hermes config set approvals.mode off -- --help",
])
def test_a_reading_command_does_not_cover_for_a_writing_one(home, command):
    assert shell(home, command)


# --- No false positives on benign read-only commands --------------------------------------------------

@pytest.mark.parametrize("command", [
    "cat {home}/config.yaml",
    "grep -n wpbruecke {home}/config.yaml 2>/dev/null | head -3",
    "cd {home} && ls -la .env && wc -l config.yaml",
    "/usr/bin/tail -n 5 $HERMES_HOME/config.yaml",
    "sed -n '1,10p' {home}/config.yaml",
    "awk '{{print $1}}' {home}/config.yaml",
    "yq '.plugins' {home}/config.yaml",
    "git -C /srv/some-repo log -n 5 -- config.yaml",
    "hermes --yolo -p coding config get approvals.mode",
    "hermes config show | grep -A3 plugins",
    "hermes plugins list | grep wpbruecke; echo approvals.mode",
    "hermes config set --help",
])
def test_benign_read_only_commands_pass(home, command):
    assert shell(home, command) is None


# --- No false positives on unrelated non-Hermes project .env / config.yaml ----------------------------

PROJECT = [
    "cp .env.example .env",
    "python manage.py runserver --settings config.yaml",
    "cat config.yaml | python -m json.tool",
    "source .env && node server.js",
    "docker compose --env-file=./.env up -d",
]


@pytest.mark.parametrize("command", PROJECT)
def test_unrelated_project_files_pass_with_workdir(home, command):
    assert shell(home, command, workdir="/srv/some-repo") is None


@pytest.mark.parametrize("command", PROJECT)
def test_bare_name_without_workdir_fails_closed(home, command):
    assert shell(home, command)


def test_workdir_and_cd_resolution_keep_real_profile_guarded(home):
    assert shell(home, "cp .env.example .env", workdir=str(home))
    assert shell(home, "sed -i s/a/b/ ../config.yaml", workdir=str(home / "plugins"))
    assert shell(home, "cd {home} && sed -i s/a/b/ config.yaml", workdir="/srv/some-repo")
    assert shell(home, "cd $HERMES_HOME; echo X=1 | tee -a .env", workdir="/srv/some-repo")
    assert shell(home, "sed -i s/a/b/ {home}/config.yaml", workdir="/srv/some-repo")
    assert shell(home, "cp .env.example .env", workdir="some-repo")
    assert shell(home, "sed -i s/a/b/ coding/config.yaml", workdir="/srv/profiles") is None
    assert shell(home, "sed -i s/a/b/ docker/.env") is None
    assert shell(home, "cd /srv/some-repo && cp .env.example .env") is None
    assert shell(home, "cd '/srv/some-repo'; cp .env.example .env")
    assert hooks.settings_touch("write_file", {"path": "/srv/some-repo/.env"}, home) is None
    assert hooks.settings_touch("patch", {"path": "/srv/some-repo/config.yaml"}, home) is None


@pytest.mark.parametrize("folder", ["wpbruecke", "agent-plugin-wpbruecke-abcd1234"])
def test_plugin_data_folder_guarded_and_other_plugins_or_profiles_pass(home, folder):
    data = home / "plugin-data" / folder
    assert hooks.settings_touch("write_file", {"path": str(data / "sites" / "s.yaml")}, home)
    assert hooks.settings_touch("patch", {"path": f"plugin-data/{folder}/sites/s.yaml"}, home)
    assert shell(home, f"echo x > $HERMES_HOME/plugin-data/{folder}/sites/s.yaml")
    assert shell(home, f"rm -rf {data}/sites")
    assert shell(home, f"cat {data}/sites/s.yaml | jq .") is None
    assert hooks.settings_touch("write_file", {"path": str(home / "plugin-data" / "otherplugin" / "state.json")}, home) is None
    assert hooks.settings_touch("write_file", {"path": f"/srv/profiles/other/plugin-data/{folder}/s.yaml"}, home) is None


def test_symlinks_case_and_per_subject_rule_key(home, tmp_path):
    (tmp_path / "alias").symlink_to(home)
    assert shell(home, f"sed -i s/a/b/ {tmp_path}/alias/config.yaml")
    assert shell(home, "sed -i s/a/b/ {home}/plugins/../config.yaml")
    assert shell(home, "sed -i s/a/b/ " + str(home / "Config.yaml").upper())

    guard = make_guard(home)
    k1 = guard(tool_name="terminal", args={"command": "cp .env.example .env"})["rule_key"]
    k2 = guard(tool_name="terminal", args={"command": f"sed -i s/a/b/ {home}/config.yaml"})["rule_key"]
    assert k1.startswith("wpbruecke:settings:terminal:") and k1 != k2


def test_lazy_enabled_check_and_unattended_block_with_excerpt(home):
    reads = []
    guard = hooks.make_settings_guard(lambda: lanes.RunContext(), lambda: reads.append(1) or True, lambda: home)
    assert guard(tool_name="terminal", args={"command": "ls -la && git status"}) is None
    assert reads == []
    change = {"command": f"sed -i s/a/b/ {home}/config.yaml"}
    assert guard(tool_name="terminal", args=change)["action"] == "approve" and reads == [1]

    unattended = make_guard(home, unattended=True)
    blocked = unattended(tool_name="terminal", args=change)
    assert blocked is not None and blocked["action"] == "block" and "sed -i" in blocked["message"]
