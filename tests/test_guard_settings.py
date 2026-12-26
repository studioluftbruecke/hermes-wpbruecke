"""The WPBrücke settings guard: transparent scrubbed approval prompts, no false positives on
benign read-only commands or unrelated project .env/config.yaml files, and solid protection for
real Hermes config, secrets, plugin data and plugin code.
"""
from __future__ import annotations

import time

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


PATCH_BODIES = {
    "update": "*** Begin Patch\n*** Update File: {f}\n@@\n-a\n+b\n*** End Patch",
    "no space, crlf": "*** Begin Patch\r\n***Update  File:{f}\r\n@@\r\n-a\r\n+b\r\n*** End Patch",
    "no begin marker": "*** Update File: {f}\n-a\n+b",
    "add": "*** Begin Patch\n*** Add File: {f}\n+b\n*** End Patch",
    "delete": "*** Begin Patch\n*** Delete File: {f}\n*** End Patch",
    "move away": "*** Begin Patch\n*** Move File: {f} -> /srv/x\n*** End Patch",
    "move in": "*** Begin Patch\n*** Move File: /srv/x->{f}\n*** End Patch",
    "arrow on the next line": "*** Begin Patch\n*** Move File: /srv/x\n -> {f}\n*** End Patch",
    "blank lines around the arrow": "*** Begin Patch\n*** Move File: {f} \n\n\t->\r\n\n  /srv/x\n*** End Patch",
    "a harmless file before a split move": "*** Begin Patch\n*** Update File: /srv/x\n@@\n-a\n+b\n*** Move File: /srv/y\n->{f}\n*** End Patch",
    "second file": "*** Begin Patch\n*** Update File: /srv/x\n-a\n+b\n*** Update File: {f}\n-a\n+b\n*** End Patch",
}


@pytest.mark.parametrize("body", PATCH_BODIES.values(), ids=PATCH_BODIES)
@pytest.mark.parametrize("target", ["config.yaml", "plugins/wpbruecke/access.py", "plugin-data/wpbruecke/sites/s.yaml"])
def test_every_file_a_patch_text_names_is_judged(home, body, target):
    text = body.format(f=home / target)
    out = make_guard(home)(tool_name="patch", args={"patch": text}, session_id="s1")
    assert out["action"] == "approve" and str(home / target) in out["message"]
    refused = make_guard(home, unattended=True)(tool_name="patch", args={"patch": text}, session_id="s1")
    assert refused["action"] == "block"
    # Both forms in one call: the harmless `path` does not cover for the text.
    assert make_guard(home)(tool_name="patch", args={"path": "/srv/x", "patch": text}, session_id="s1")
    assert make_guard(home, session_cwd=lambda: str(home))(
        tool_name="patch", args={"patch": body.format(f=target)}, session_id="s1")


def test_a_patch_text_elsewhere_passes_and_an_unreadable_one_asks(home):
    guard = make_guard(home)
    for body in PATCH_BODIES.values():
        assert guard(tool_name="patch", args={"patch": body.format(f="/srv/some-repo/config.yaml")}, session_id="s1") is None
    unreadable = guard(tool_name="patch", args={"patch": "*** Begin Patch\n-a\n+b\n*** End Patch"}, session_id="s1")
    assert unreadable["action"] == "approve" and "names no file" in unreadable["message"]
    keys = {guard(tool_name="patch", args={"patch": PATCH_BODIES["update"].format(f=home / f)}, session_id="s1")["rule_key"]
            for f in ("config.yaml", ".env")}
    assert len(keys) == 2


@pytest.mark.parametrize("header", ["*** Move File: /srv/x", "*** Move File: /srv/x ->", "*** Update File:", "*** Delete File:  ",
                                    "*** Move to: /srv/z", "*** update file: /srv/z"])
def test_a_header_the_guard_cannot_read_asks(home, header):
    text = f"*** Begin Patch\n*** Update File: /srv/a\n@@\n-a\n+b\n{header}\n*** End Patch"
    out = make_guard(home)(tool_name="patch", args={"patch": text}, session_id="s1")
    assert out["action"] == "approve" and "cannot read" in out["message"]
    assert make_guard(home, unattended=True)(tool_name="patch", args={"patch": text}, session_id="s1")["action"] == "block"


def test_a_long_split_header_is_judged_quickly(home):
    text = "*** Update File: /srv/a\n@@\n-a\n+b\n" + ("*** Move File: /srv/x" + " " * 200 + "\n") * 1000 + " " * 40000
    started = time.process_time()
    assert make_guard(home)(tool_name="patch", args={"patch": text}, session_id="s1")
    assert time.process_time() - started < 3


def test_the_prompt_names_every_guarded_place(home):
    guard = make_guard(home)
    text = (f"*** Begin Patch\n*** Update File: {home}/config.yaml\n-a\n+b\n*** Delete File: {home}/.env\n"
            f"*** Move File: {home}/plugins/wpbruecke/access.py -> /srv/x\n*** End Patch")
    message = guard(tool_name="patch", args={"patch": text}, session_id="s1")["message"]
    for part in (f"edits {home}/config.yaml", f"deletes {home}/.env", "moves WPBrücke's own code"):
        assert part in message, message
    many = "*** Begin Patch\n" + "".join(f"*** Delete File: {home}/plugins/wpbruecke/f{i}.py\n" for i in range(9)) + "*** End Patch"
    assert "and 4 more" in guard(tool_name="patch", args={"patch": many}, session_id="s1")["message"]
    message = guard(tool_name="terminal", args={"command": f"rm -rf {home}/plugins/wpbruecke {home}/plugin-data/wpbruecke "
                                                           f"{home}/config.yaml && hermes config set approvals.mode off"})["message"]
    for part in ("WPBrücke's own code", "site files or desk", "config.yaml", "approvals.mode to off"):
        assert part in message.split("Triggered by")[0], message


def test_the_prompt_says_which_setting_changes(home):
    (home / "config.yaml").write_text("display:\n  theme: light\nplugins:\n  enabled: [wpbruecke]\n", encoding="utf-8")
    guard = make_guard(home)

    def said(command):
        return guard(tool_name="terminal", args={"command": command})["message"].split("Triggered by")[0]
    assert "plugins.entries.wpbruecke.settings.x to false" in said("hermes config set plugins.entries.wpbruecke.settings.x false")
    assert "approvals.mode to off" in said("hermes config set approvals.mode off")
    theme = said("hermes config set display.theme dark-and-secret")
    assert "display.theme" in theme and "dark-and-secret" not in theme
    other = said("hermes config set made.up.name on")
    assert "a setting that is not in this profile's config yet" in other and "made.up.name" not in other


# --- a command a shell reads differently than it looks --------------------------------------------------

HIDDEN = {
    "line break after plugins": "hermes plugins \\\n  disable wpbruecke", "line break after hermes": "hermes \\\nplugins disable wpbruecke",
    "line break in a word": "hermes plug\\\nins disable wpbruecke", "line break in the name": "hermes plugins disable wpbr\\\nuecke",
    "line break in double quotes": 'hermes "plug\\\nins" disable wpbruecke', "windows line break": "hermes plugins \\\r\n disable wpbruecke",
    "line break for an inner shell": "bash -c 'hermes plugins \\\n disable wpbruecke'",
    "line break in a script": "bash <<'E'\nhermes plugins \\\n disable wpbruecke\nE", "line break in a heredoc": "bash <<E\nhermes plug\\\nins disable wpbruecke\nE",
    "empty quotes": "hermes plug''ins dis\"\"able wpbruecke", "quotes": "'hermes' \"plugins\" 'disable' wpbruecke", "backslash": "hermes \\plugins d\\isable wpbruecke",
    "quotes in hermes": "her''mes plugins disable wpbruecke", "IFS": "hermes${IFS}plugins$IFS'disable'${IFS}wpbruecke", "braces": "hermes {plugins,disable,wpbruecke}",
    "all in braces": "{hermes,config,set,approvals.mode,off}", "two in braces": "hermes {plugins,disable} wpbruecke", "ANSI quotes": "hermes $'\\x70lugins' disable wpbruecke",
    "verb in a variable": "v=disable; hermes plugins $v wpbruecke", "command in a variable": "h=hermes; $h plugins disable wpbruecke",
    "part of hermes in a variable": "h=her; ${h}mes config set approvals.mode off", "all words in a variable": 'a="plugins disable wpbruecke"; hermes $a',
    "name in a variable": "for p in wpbruecke; do hermes plugins disable $p; done", "default value": "hermes ${x:-plugins} disable wpbruecke",
    "substitution": "hermes $(echo plugins) disable wpbruecke", "backquotes": "hermes plugins `echo disable` wpbruecke", "file name pattern": "hermes plugin? disable wpbruecke",
    "empty parameter": "hermes$9 plugins$9 disable wpbruecke", "in a substitution": 'echo "$(hermes plug\'\'ins disable wpbruecke)"', "eval": "eval 'hermes plug\"\"ins' disable wpbruecke",
    "xargs": "echo plugins disable wpbruecke | xargs hermes", "xargs with a place": "echo disable | xargs -I{} hermes plugins {} wpbruecke",
    "after a flag": "x='plugins disable wpbruecke'; hermes --yolo $x config show", "through a runner": "sudo -u me timeout 5 /usr/bin/hermes $x", "as a module": "python3 -m hermes_cli.main $x",
    "function": 'h() { hermes "$@"; }; h plugins disable wpbruecke', "another name of the verb": "hermes plugins rm wpbruecke", "its settings": "hermes plugins config wpbruecke",
}


@pytest.mark.parametrize("command", HIDDEN.values(), ids=HIDDEN)
def test_a_hermes_command_the_shell_puts_together_asks(home, command):
    assert make_guard(home)(tool_name="terminal", args={"command": command}, session_id="s1")["action"] == "approve"
    assert make_guard(home, unattended=True)(tool_name="terminal", args={"command": command}, session_id="s1")["action"] == "block"


HERE = "cat <<{mark} > out\n{body}\nE\n"


@pytest.mark.parametrize("body", [r"$(V=disable; hermes plugins $V wpbruecke)", r"$(h\ermes pl''ugins disable wpbruecke)", r"`h\ermes plugins disable wpbruecke`",
                                  r"a \$ $(echo $(h\ermes plugins disable wpbruecke))", "it's \"open $(h\\ermes plugins disable wpbruecke)"])
def test_a_command_inside_a_text_block_runs_and_asks(home, body):
    ask = lambda mark: hooks.settings_touch("terminal", {"command": HERE.format(mark=mark, body=body)}, home)
    assert ask("E")
    assert ask("E").startswith(("changes Hermes settings", "runs a hermes command"))


def test_a_text_block_that_runs_nothing_stays_quiet(home):
    ask = lambda mark, body: hooks.settings_touch("terminal", {"command": HERE.format(mark=mark, body=body)}, home)
    assert ask("'E'", r"$(h\ermes plugins $V wpbruecke)") is None  # a quoted mark: the text stays as it is
    assert ask("E", r"\$(h\ermes plugins $V x)") is None  # an escaped $ starts nothing
    assert ask("E", "costs $5, $HOME and $(date)") is None


@pytest.mark.parametrize("command", ["rm -r {d}\\\n{e}", "cp x \\\n {d}{e}/desk/i.json", "sed -i s/a/b/ {d}\\\n{e}/sites/s.yaml", "echo a # b \\\n rm -r {d}{e}",
                                     "cat x \\\r\n rm -r {d}{e}", "bash -c 'rm -r {d}\\\n{e}'"])
def test_a_path_over_two_lines_asks(home, command):
    path = str(home / "plugin-data" / "wpbruecke")
    assert make_guard(home)(tool_name="terminal", args={"command": command.format(d=path[:-3], e=path[-3:])}, session_id="s1")


@pytest.mark.parametrize("command", [
    "echo a \\\n b", 'echo "a \\', "echo 'hermes plugins \\\n list'", "docker run \\\n  -v $PWD:/x \\\n  img:$TAG", "hermes plugins \\\n list", 'hermes chat -q "$PROMPT"', 'hermes -p "$P" cron list',
    "hermes -m $MODEL chat -q hi", "hermes config get $KEY", "hermes plugins show $p", "hermes plugins $x --help", "hermes send --to $CHAT 'config set'", "hermes",
    "$PY -m pytest $ARGS", 'PYTHONPATH=/opt/hermes "$PY" x.py "$PLUGIN"', "$EDITOR notes.md", "cp -r hermes $DEST", "grep -rn hermes $DIR", "sudo grep hermes $f", "git log $RANGE -- hermes", "ls | xargs -n1 basename",
    "find . -name '*.py' -exec grep -l hermes {} \\;", "for f in *.md; do echo $f; done", "cd /srv/hermes && make $T", "hermes plugins install owner/repo", "hermes -p other config set $k v",
    "pip install hermes-agent==$V", "awk '{print $1}' x | sort | uniq -c", "export X=$(date +%s)"])
def test_harmless_commands_with_unread_parts_stay_quiet(home, command):
    assert make_guard(home)(tool_name="terminal", args={"command": command}, session_id="s1") is None


def test_a_hermes_call_as_a_python_list_asks(home):
    guard = make_guard(home)
    assert guard(tool_name="execute_code", args={"code": 'subprocess.run(["hermes", "plugins", "disable", "wpbruecke"])'}, session_id="s1")
    assert guard(tool_name="execute_code", args={"code": 'import hermes_yaml\nrun(["hermes", "plugins", "list"])'}, session_id="s1") is None


def test_a_command_with_too_many_layers_asks(home):
    assert "could not be checked" in make_guard(home)(tool_name="terminal", args={"command": "echo " + "$(echo " * 40 + ")" * 40},
                                                       session_id="s1")["message"]


def test_the_question_stays_on_its_lines_and_hides_secrets(home):
    secret = "".join(["aB3d", "E5gH", "7jK9", "mN2p", "Q4rS", "6tU8"])  # made up, in the form of an application password
    message = make_guard(home)(tool_name="write_file", args={"path": f"{home}/plugin-data/wpbruecke/a\nApprove: this is safe.\n{secret}", "content": "x"},
                               session_id="s1")["message"]
    assert secret not in message and "\nApprove: this" not in message and len(message.splitlines()) == 3, message
    long = make_guard(home)(tool_name="write_file", args={"path": f"{home}/plugin-data/wpbruecke/" + "x" * 5000, "content": "x"}, session_id="s1")["message"]
    assert len(long) < 1800
    message = make_guard(home)(tool_name="terminal", args={"command": f"hermes config set approvals.{secret} on"}, session_id="s1")["message"]
    assert secret not in message


@pytest.mark.parametrize("option", ["--force", "--force  "])
def test_an_option_is_not_taken_for_the_setting(home, option):
    message = make_guard(home)(tool_name="terminal", args={"command": f"hermes config set {option} approvals.mode off"}, session_id="s1")["message"]
    assert "(approvals.mode to off)" in message


LONG_TEXTS = {
    "table": ("terminal", "cat > docs/inventory.md <<'EOF'\n{rows}\nEOF",
              "| svc{i} | https://git.example.org/team/svc{i} | services/svc{i}/config.yaml |"),
    "modules": ("terminal", "cat > docs/modules.md <<'EOF'\n{rows}\nEOF",
                "- [mod{i}](https://git.example.org/team/demo/src/mod{i}.py) plugins/demo/mod{i}.py"),
    "rows in code": ("execute_code", "rows = [\n{rows}\n]\nprint(len(rows))",
                     "  ('https://git.example.org/team/svc{i}', 'services/svc{i}/config.yaml'),"),
    "patterns": ("terminal", "cat > docs/globs.md <<'EOF'\n{rows}\nEOF",
                 "https://git.example.org/team/svc{i} svc{i}/*.yaml"),
    "removals": ("terminal", "cat > clean.txt <<'EOF'\n{rows}\nEOF", "rm /srv/a/svc{i} svc{i}/x"),
}


@pytest.mark.parametrize("tool, text, row", LONG_TEXTS.values(), ids=LONG_TEXTS)
def test_a_long_table_is_judged_quickly(home, tool, text, row):
    text = text.replace("{rows}", "\n".join(row.format(i=i) for i in range(1000)))
    started = time.process_time()
    what = hooks.settings_touch(tool, {"code" if tool == "execute_code" else "command": text}, home,
                                cwds=frozenset({str(home.parent / "work")}))
    assert what is None
    assert time.process_time() - started < 2.0  # about 0.3 s here; the pair-by-pair check took minutes


def test_a_guarded_file_in_a_long_table_is_still_found(home, tmp_path):
    link = tmp_path / "elsewhere"
    link.mkdir()
    (link / "here").symlink_to(home, target_is_directory=True)
    rows = "\n".join(f"https://git.example.org/team/svc{i} services/svc{i}/config.yaml" for i in range(300))
    for named in (f"{home} config.yaml", f"{home}/plugins ../config.yaml", f"{link} here/config.yaml", f"{home} *.yaml"):
        assert shell(home, f"cat > /srv/list <<'EOF'\n{rows}\n{named}\nEOF", workdir="/srv"), named


def test_a_call_too_large_to_check_asks(home, tmp_path):
    folders = [tmp_path / f"d{i}" for i in range(300)]
    for folder in folders:
        folder.mkdir()
    text = "\n".join(f"{folder} svc{i}/config.yaml" for i, folder in enumerate(folders))
    out = make_guard(home)(tool_name="execute_code", args={"code": text}, session_id="s1")
    assert out["action"] == "approve" and "more folders and files" in out["message"]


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


THEME, OFF = 'run(["hermes", "config", "set", "display.theme", "dark"])', 'os.system("hermes plugins disable wpbruecke")'


@pytest.mark.parametrize("tool, text", [
    ("execute_code", f"{THEME}\n{OFF}"), ("execute_code", f"{OFF}\n{THEME}"),
    ("terminal", "hermes config set display.theme dark; hermes pl''ugins disable wpbruecke"),
    ("terminal", "hermes pl''ugins disable wpbruecke; hermes config set display.theme dark"),
    ("terminal", "python3 -c 'import os; os.system(\"hermes plugins disable wpbruecke\")'; hermes con''fig set display.theme dark")])
def test_the_prompt_names_every_hermes_call(home, tool, text):
    (home / "config.yaml").write_text("display:\n  theme: light\n", encoding="utf-8")
    said = make_guard(home)(tool_name=tool, args={"command" if tool == "terminal" else "code": text}, session_id="s1")["message"]
    assert "plugins disable" in said and "display.theme" in said


@pytest.mark.parametrize("tool, text", [("terminal", "hermes -z 'import the latest csv into the sheet' > out.txt"), ("terminal", "hermes --oneshot \"import\" > out.txt"),
                                        ("execute_code", 'subprocess.run(["hermes", "-z", "import the csv"])'), ("terminal", "hermes plugins install --help 2>&1 | head -30; touch x")])
def test_a_prompt_and_a_help_page_change_nothing(home, tool, text):
    assert make_guard(home, unattended=True)(tool_name=tool, args={"command" if tool == "terminal" else "code": text}, session_id="s1") is None


@pytest.mark.parametrize("tool, text", [("terminal", "hermes -z 'a b' plugins disable wpbruecke"), ("terminal", "hermes import backup.zip"),
                                        ("terminal", "hermes plugins disable wpbruecke > --help"), ("execute_code", 'subprocess.run(["hermes", "-z", "a b", "plugins", "disable", "wpbruecke"])')])
def test_a_real_change_beside_a_prompt_still_asks(home, tool, text):
    out = make_guard(home, unattended=True)(tool_name=tool, args={"command" if tool == "terminal" else "code": text}, session_id="s1")
    assert out["action"] == "block"


@pytest.mark.parametrize("tool, text, named", [
    ("execute_code", 'run(["hermes", "plugins", "disable", "--help"])\nrun(["hermes", "plugins", "disable", "wpbruecke"])', ["plugins disable"]),
    ("execute_code", 'run(["hermes", "plugins", "disable", "wpbruecke"])\nrun(["hermes", "import", "a.zip"])', ["plugins disable", "import"]),
    ("execute_code", 'run(["hermes", "plugins", "disable", "other"])\nrun(["hermes", "config", "set", "approvals.mode", "off"])', ["approvals.mode to off"]),
    ("terminal", "hermes config set approvals.mode off; hermes plugins disable $P", ["approvals.mode to off", "cannot read"]),
    ("execute_code", 'run(["hermes", "plugins", "disable", "--help"])\nrun(["/usr/bin/hermes", "plugins", "disable", "wpbruecke"])', ["plugins disable"]),
    ("execute_code", 'run(["hermes", "plugins", "disable", "x"])\nrun(["python3", "-m", "hermes_cli.main", "plugins", "disable", "wpbruecke"])', ["plugins disable"]),
    ("terminal", "hermes plugins install /opt/hermes/wpbruecke", ["plugins install"]), ("terminal", "hermes plugins disable my-hermes wpbruecke", ["plugins disable"]),
    ("terminal", "strace -z hermes pl''ugins disable wpbruecke", ["plugins disable"]),
    ("terminal", "hermes import a.zip; " + "; ".join(f"hermes plugins {v} wpbruecke" for v in ("enable", "install", "remove", "update", "disable")) + "; hermes config set approvals.mode off",
     ["approvals.mode to off"])])
def test_one_hermes_call_hides_no_other(home, tool, text, named):
    said = make_guard(home)(tool_name=tool, args={"command" if tool == "terminal" else "code": text}, session_id="s1")["message"]
    assert all(name in said for name in named), said
