"""The agent lane's gates: Hermes' approval card for writes, one-use tickets, the unattended refusal,
and the guard that keeps the agent from widening its own rules (design rules 2 and 3).

``pre_tool_call`` returns Hermes' public directive ``{"action": "approve", "message", "rule_key"}``
so Hermes asks the person with the plan's text, or ``{"action": "block", "message"}``, or None. The
plugin never approves anything itself. Hermes skips a hook that raises, so the gate leaves a one-use
ticket for exactly the call it sent to the card, and the handler refuses a card-needing call without
one; ``post_approval_response`` revokes tickets on deny. Hooks are process-wide in the multiplexed
gateway, so every hook first checks that WPBrücke is on in the running profile.
"""
from __future__ import annotations

import fnmatch
import hashlib
import itertools
import json
import os
import re
import shlex
import stat
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from . import profile as profile_mod
from . import redact as redact_mod
from . import shelltext

RULE_PREFIX = "plugin_rule:"
RULE_NS = "wpbruecke:"


class Tickets:
    APPROVED = frozenset({"once", "session", "always"})

    def __init__(self, ttl_s: float = 900.0, clock: Optional[Callable[[], float]] = None) -> None:
        self.ttl_s, self._clock, self._t, self._lock = ttl_s, clock or time.monotonic, {}, threading.Lock()

    @staticmethod
    def key(tool: str, session_id: Any, args: Any) -> str:
        material = json.dumps({"t": tool, "s": str(session_id or ""), "a": args if isinstance(args, dict) else {}},
                              sort_keys=True, default=str)
        return hashlib.sha256(material.encode()).hexdigest()

    def issue(self, key: str, rule_key: str) -> None:
        with self._lock:
            self._t.setdefault(key, []).append((self._clock(), rule_key))

    def take(self, key: str) -> bool:
        with self._lock:
            now = self._clock()
            live = [t for t in self._t.get(key, []) if now - t[0] <= self.ttl_s]
            if not live:
                self._t.pop(key, None)
                return False
            live.pop(0)
            if live:
                self._t[key] = live
            else:
                self._t.pop(key, None)
            return True

    def revoke(self, key: str) -> None:
        with self._lock:
            self._t.pop(key, None)

    def revoke_rule(self, rule_key: str) -> None:
        with self._lock:
            for k in list(self._t):
                kept = [t for t in self._t[k] if t[1] != rule_key]
                if kept:
                    self._t[k] = kept
                else:
                    del self._t[k]


TICKETS = Tickets()


def block(code: str, message: str) -> dict:
    text = f"refused ({code}): {message}"
    if "Nothing was sent" not in text:
        text += " Nothing was sent to WordPress."
    return {"action": "block", "message": text}


class Spec:
    """How the gate sees one tool: whether a call writes, its plan text, whether it needs a card."""

    def __init__(self, gated: Callable[[dict], bool], decide: Callable[[dict, Any], dict]) -> None:
        self.gated, self.decide = gated, decide


def make_gate(specs: dict, run_context: Callable[[], Any], enabled_here: Callable[[], bool],
              tickets: Tickets = TICKETS):
    """``specs[tool].decide(args, run)`` -> {"verdict": allow|card|block, "message", "rule_key", "code"}."""

    def wpbruecke_write_gate(tool_name: str = "", args: Any = None, session_id: str = "", **_: Any):
        spec = specs.get(tool_name)
        if spec is None:
            return None
        args = args if isinstance(args, dict) else {}
        if not spec.gated(args):
            return None
        try:
            if not enabled_here():
                return None
        except Exception:
            pass
        key = tickets.key(tool_name, session_id, args)
        tickets.revoke(key)  # first, so nothing below leaves an older ticket usable
        try:
            d = spec.decide(args, run_context())
        except Exception as e:  # fail closed
            return block("internal", f"{type(e).__name__}: {e}")
        if d["verdict"] == "block":
            return block(d.get("code", "refused"), d["message"])
        if d["verdict"] == "allow":
            return None
        rule_key = d.get("rule_key") or f"{RULE_NS}{tool_name}"
        tickets.issue(key, rule_key)
        return {"action": "approve", "message": d["message"], "rule_key": rule_key}

    return wpbruecke_write_gate


def make_observer(tickets: Tickets = TICKETS):
    def wpbruecke_approval_observer(pattern_key: str = "", choice: Any = None, **_: Any) -> None:
        rule = str(pattern_key or "")
        rule = rule[len(RULE_PREFIX):] if rule.startswith(RULE_PREFIX) else rule
        if rule.startswith(RULE_NS) and str(choice or "") not in Tickets.APPROVED:
            tickets.revoke_rule(rule)
    return wpbruecke_approval_observer


# --- The agent may not quietly loosen its own guardrails ---------------------------------------------
#
# The guard watches this profile's own settings: its config.yaml and .env, the plugin copy it loaded,
# WPBrücke's data folder (site files carry the access level, packs, build.gates and automations),
# `hermes` commands that change this profile or this plugin, and WPBrücke's Desktop page mutation routes.
# The same names elsewhere (another profile's config, a repo's .env, a checkout of this plugin that is
# not the loaded one, another plugin's data) are not its business.
#
# A shell command is judged in two steps. First: can it write? It cannot when every part of its pipeline
# is a reader (_READERS, _SUBCOMMAND_READERS) without a writing argument and nothing is redirected into
# a file. Code for execute_code is never a reader. Second, only for a command that may write: where do
# the names in it point (_named)? A relative name is read in the folder the call starts in; when unknown,
# it fails closed as possibly this profile.

GUARDED_TOOLS = ("write_file", "patch", "terminal", "execute_code")
PLUGIN_DIR = "wpbruecke"
DATA_MARKER = "agent-plugin-wpbruecke"
_DATA_FOLDERS = (f"plugin-data/{PLUGIN_DIR}", f"plugin-data/agent-plugin-{PLUGIN_DIR}-")
_SETTINGS_FILES = ("config.yaml", ".env")
_SETTINGS_KEYS = ("plugins.entries.wpbruecke", "approvals.mode")
_PATH_WORD_RE = re.compile(r"[\w.~${}/+@%*?,-]+")
_GLOB_CHARS = frozenset("*?[")
_BRACE_RE = re.compile(r"(?<!\$)\{([^{}]*,[^{}]*)\}")
_HARMLESS_REDIRECT_RE = re.compile(r"\d*>&\d+|\d*>\s*/dev/null")
_READERS: dict = {
    **dict.fromkeys(("cat", "head", "tail", "less", "grep", "rg", "ls", "stat", "wc", "diff", "file",
                     "cd", "pwd", "echo", "test", "[", "cut", "tr", "nl", "jq", "du")),
    "find": re.compile(r"-(?:delete|exec|execdir|ok|okdir|fprint0?|fprintf|fls)"),
    "sort": re.compile(r"-[a-zA-Z]*o.*", re.S),
    "uniq": re.compile(r"[^-].*", re.S),
    "sed": re.compile(r"-[a-zA-Z]*[if].*|.*(?:^|[^\w.-])[wWe](?:\s+\S|$).*", re.S),
    "awk": re.compile(r"-[if].*|.*(?:>|\||system).*", re.S),
    "yq": re.compile(r"-[a-zA-Z]*[is].*", re.S),
}
_LONG_WRITERS: dict = {
    "sed": ("in-place", "file"),
    "sort": ("output",),
    "awk": ("include", "file", "load"),
    "git": ("output", "open-files-in-pager", "config-env", "git-dir", "work-tree"),
    "docker-compose": ("output",),
    "yq": ("inplace", "split-exp"),
}
_SUBCOMMAND_READERS: dict = {
    "git": (frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace"}),
            frozenset({"status", "diff", "log", "show", "grep", "blame", "ls-files", "ls-tree", "rev-parse",
                       "describe", "cat-file", "shortlog", "check-ignore", "add", "commit"}),
            re.compile(r"-O.*|-c", re.S)),
    "docker-compose": (frozenset({"-f", "--file", "-p", "--project-name", "--project-directory", "--profile",
                                  "--env-file", "--ansi", "--progress", "--parallel"}),
                       frozenset({"config", "ps", "logs", "ls", "images", "top", "version"}),
                       re.compile(r"-o", re.S)),
}
_SHELL_OPERATORS = frozenset("();<>|&")
_QUOTES = str.maketrans("", "", "'\"")
_SHELL_VAR_RE = re.compile(r"\$(\{)?(HERMES_HOME|HOME|OLDPWD|PWD)(?(1)(?::?[-=?][^}]*)?\}|(?![A-Za-z0-9_]))")
_CD_RE = re.compile(r"(?<![\w./-])(?:cd|pushd|popd)(?![\w./-])|OLDPWD")
_MOVE_RE = re.compile(_CD_RE.pattern + r"|(?<![\w-])-C(?!\s*['\"]?[/~$])")
_LEADING_CD_RE = re.compile(r"\s*cd\s+(\S+)\s*(?:&&|$)")
_RUNS_ANYWAY_RE = re.compile(r"[;\n()]|\|\||(?<![&>])&(?![&>])")
_PLUGIN_VERBS = ("disable|enable|install|remove|rm|uninstall|update|config|configure|settings|adopt|trust-update-url")
_HERMES_FLAGS = r"(?P<flags>(?:\s+--?\w[\w-]*(?:=\S+)?(?:\s+[^\s-]\S*)?){0,30})\s+"
_HERMES_READ_RE = re.compile(r"hermes" + _HERMES_FLAGS
                             + r"(?:config\s+(?:get|show|path|env-path)|plugins\s+(?:list|show))\b")
_HERMES_CALL_RE = re.compile(r"(?:\bhermes(?![\w.-])|\bhermes_cli(?:\.main)?(?![\w.]))" + _HERMES_FLAGS
                             + r"(?:import\b|config\s+(?:set|unset|edit|migrate|reset)\b|"
                             rf"plugins\s+(?:{_PLUGIN_VERBS})(?![\w-])(?P<plugin>(?:(?!(?<![\w.-])hermes(?:_cli(?:\.main)?)?\s)[^|;&\n])*))")
_HERMES_MANY_FLAGS_RE = re.compile(r"\bhermes(?:_cli(?:\.main)?)?(?:\s+--?\w[\w-]*(?:=\S+)?(?:\s+[^\s-]\S*)?){31}")
_PROFILE_FLAG_RE = re.compile(r"(?:-p|--profile)(?:\s+|=)([\w.-]+)")
_PAGE_ROUTE_RE = re.compile(rf"/api/plugins/{PLUGIN_DIR}/"
                            r"(?:sites/[^/\s'\"]+/(confirm|revoke)|"
                            r"desk/[^/\s'\"]+/(publish|schedule|apply)|"
                            r"build/[^/\s'\"]+/(gate))(?![\w-])")
_CONFIG_SET_RE = re.compile(r"\bconfig\s+(?:set|unset)\s+(?:--?[\w-]+\s+){0,5}['\"]?([\w.-]{1,120})['\"]?(?:\s+['\"]?(true|false|on|off)\b)?", re.I)
_ENV_SECRET_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9_])((?:[A-Z0-9_]*_)?(?:KEY\d*|TOKEN|SECRET|PASSWORD|PASSWD|PASS|PWD)=)"
    r"(\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^\s&\"'<>]+)"
)

PLUGIN_ROOT = Path(__file__).resolve().parent
_HINTS = (PLUGIN_DIR, PLUGIN_ROOT.name.lower(), "plugin-data", "hermes", *_SETTINGS_FILES, *_SETTINGS_KEYS)
_PLACES = {
    "code": "WPBrücke's own code",
    "data": "WPBrücke's site files or desk",
    "settings": "config.yaml, .env or WPBrücke's settings",
    "holder": "a folder that holds WPBrücke's settings, data or code",
}
_ROUTES = {
    "confirm": "confirms a site's access level through WPBrücke's page route",
    "revoke": "revokes a site's access through WPBrücke's page route",
    "publish": "publishes a desk item through WPBrücke's page route",
    "schedule": "schedules a desk item through WPBrücke's page route",
    "apply": "applies a staged copy through WPBrücke's page route",
    "gate": "decides a build gate through WPBrücke's page route",
}


def _code_roots(home: Optional[Path]) -> list:
    roots = [PLUGIN_ROOT]
    if home is not None:
        link = Path(home) / "plugins" / PLUGIN_DIR
        roots.append(link)
        try:
            roots.append(link.resolve())
        except OSError:
            pass
    return roots


def _is_plugin_code(path: Path, home: Optional[Path]) -> bool:
    if not path.is_absolute():
        return f"plugins/{PLUGIN_DIR}/" in f"{path.as_posix()}/"
    candidates = [path]
    try:
        candidates.append(path.resolve())
    except (OSError, RuntimeError, ValueError):
        pass
    for p in candidates:
        for root in _code_roots(home):
            try:
                p.relative_to(root)
                return True
            except ValueError:
                continue
    return False


def _variants(path: Path) -> set:
    out = {os.path.normpath(str(path))}
    try:
        out.add(str(path.resolve()))
    except (OSError, RuntimeError, ValueError):
        pass
    return out


def _spellings(path: Path) -> set:
    return {v.lower() for v in _variants(path)}


def _is_plugin_data(path: Path, home: Optional[Path]) -> bool:
    if home is None or not path.is_absolute():
        markers = list(_DATA_FOLDERS)
    else:
        markers = [f"{h}/{d}" for h in _spellings(Path(home)) for d in _DATA_FOLDERS]
    return any(marker in spelling for spelling in _spellings(path) for marker in markers)


def _user_homes(home: Optional[Path]) -> list:
    homes = [str(Path.home())]
    if home is not None and (Path(home) / "home").is_dir():
        homes.append(str(Path(home) / "home"))
    return homes


def _tilde(word: str, user_home: str) -> str:
    if word == "~" or word.startswith("~/"):
        return user_home + word[1:]
    return os.path.expanduser(word)


def _expand_vars(text: str, home: Path, user_home: str) -> str:
    values = {"HERMES_HOME": str(home), "HOME": user_home, "PWD": ".", "OLDPWD": "."}
    return _SHELL_VAR_RE.sub(lambda m: values[m.group(2)], text)


def _expand(word: str, home: Path, user_home: str) -> str:
    return _tilde(_expand_vars(word, home, user_home), user_home)


def _start_folder(command: str, workdir: Any, home: Path, user_home: str, moves_re: "re.Pattern" = _MOVE_RE) -> str:
    folder = _tilde(str(workdir or ""), user_home)
    moves = len(moves_re.findall(command))
    if moves:
        lead = _LEADING_CD_RE.match(command)
        if not lead or moves > 1 or _RUNS_ANYWAY_RE.search(command, lead.end()):
            return ""
        target = _expand(lead.group(1).translate(_QUOTES), home, user_home)
        if target.startswith(("-", "~")) or "$" in target or "`" in target:
            return ""
        folder = os.path.join(folder, target)
    return os.path.normpath(folder) if os.path.isabs(folder) else ""


def _relative_data(word: str) -> bool:
    return any(d in os.path.normpath(word).lower() for d in _DATA_FOLDERS)


def _braces(word: str, limit: int = 64) -> list:
    out, todo = [], [word]
    while todo and len(out) + len(todo) <= limit:
        w = todo.pop()
        m = _BRACE_RE.search(w)
        if not m:
            out.append(w)
            continue
        todo.extend(w[:m.start()] + alt + w[m.end():] for alt in m.group(1).split(","))
    return out + todo


def _words(flat: str, user_home: str) -> set:
    out = set()
    for word in set(_PATH_WORD_RE.findall(flat)):
        for whole in _braces(word):
            for part in whole.split(","):
                part = part.strip("{}")
                if part:
                    out.add(_tilde(part, user_home))
    return out


class _Targets:
    def __init__(self, home: Path) -> None:
        data = [home / "plugin-data" / PLUGIN_DIR]
        try:
            data += sorted((home / "plugin-data").glob(f"agent-plugin-{PLUGIN_DIR}-*"))
        except (OSError, ValueError):
            pass
        self.files = set().union(*(_spellings(home / n) for n in _SETTINGS_FILES))
        self.data = set().union(*(_spellings(d) for d in data))
        self.code = set().union(*(_spellings(r) for r in _code_roots(home)))
        self.holders = {str(parent) for s in self.files | self.data | self.code
                        for parent in Path(s).parents if str(parent) != "/"}
        self.roots = _code_roots(home)
        self._root_names = {str(r) for r in self.roots}
        self._data_marks = [f"{h}/{d}" for h in _spellings(home) for d in _DATA_FOLDERS]
        self._above = tuple(self.holders)

    def kinds(self, paths: set) -> set:
        """What the spelled-out `paths` are; a folder that only holds a guarded place is not named here."""
        low = [p.lower() for p in paths]
        return {kind for kind, hit in (
            ("code", any(p == r or p.startswith(r + "/") for p in paths for r in self._root_names)),
            ("data", any(mark in p for p in low for mark in self._data_marks)),
            ("settings", not self.files.isdisjoint(low))) if hit}

    def leads_here(self, folder: str) -> bool:
        """Can a name below `folder` be a guarded place, links left out?"""
        low = folder.lower()
        return low in ("/", "//") or low.endswith(self._above) or bool(self.kinds({folder}))

    def glob(self, pattern: str) -> set:
        kinds = (("settings", self.files), ("data", self.data), ("code", self.code), ("holder", self.holders))
        parts = pattern.split("/")
        return {kind for kind, spellings in kinds if any(_glob_hit(s.split("/"), parts) for s in spellings)}

    def at(self, place: str) -> set:
        if _GLOB_CHARS.intersection(place):
            return self.glob(os.path.normpath(place).lower())
        path = Path(place)
        return (self.kinds({str(path)} | _variants(path))
                | ({"holder"} if _spellings(path) & self.holders else set()))

    def names(self) -> set:
        out = {Path(s).name for s in self.files | self.data | self.code | self.holders}
        for root in self.roots:
            for _, folders, files in itertools.islice(os.walk(root), 200):
                out.update(n.lower() for n in folders + files if n != "__pycache__" and not n.endswith(".pyc"))
        return out


class _TooManyPlaces(Exception):
    """More folders and names than one check may look at: the call asks."""


class _Folders:
    """Folders a text names, for reading its relative names in. A long text names many of both, so only
    the folders from which a name can reach a guarded place count: the ones above it, and real folders
    where the name crosses a link."""
    MAX_LOOKUPS = 50_000

    def __init__(self, folders: set, targets: _Targets) -> None:
        self._folders, self._targets = folders, targets
        self._by_climb: dict = {}
        self._lookups = 0

    def _after(self, climb: int) -> "tuple[list, list]":
        if climb not in self._by_climb:
            places = self._folders
            for _ in range(climb):
                places = {os.path.dirname(p) for p in places}
            self._by_climb[climb] = ([p for p in places if self._targets.leads_here(p)],
                                     [p for p in places if os.path.isdir(p)])
        return self._by_climb[climb]

    def above(self, word: str) -> "tuple[list, str]":
        """The folders above a guarded place that `word` starts in after its leading `../`, and its rest."""
        climb, rest = _climb(os.path.normpath(word))
        return self._after(climb)[0], rest

    def places(self, word: str) -> set:
        above, rest = self.above(word)
        out = {os.path.normpath(os.path.join(p, rest)) for p in above}
        if self._folders and "data" in self._targets.kinds({"/" + rest}):
            out.add("/" + rest)
        for climb, tail in {_climb(os.path.normpath(word)), _climb(word)}:
            for folder in self._after(climb)[1]:
                self._lookups += 1
                if self._lookups > self.MAX_LOOKUPS:
                    raise _TooManyPlaces
                if _crosses_link(folder, tail):
                    out |= _variants(Path(os.path.join(folder, tail)))
        return out


def _climb(word: str) -> "tuple[int, str]":
    parts = [p for p in word.split("/") if p not in ("", ".")]
    up = next((i for i, p in enumerate(parts) if p != ".."), len(parts))
    return up, "/".join(parts[up:])


def _crosses_link(folder: str, tail: str) -> bool:
    for part in tail.split("/"):
        folder = os.path.join(folder, part)
        try:
            if stat.S_ISLNK(os.lstat(folder).st_mode):
                return True
        except (OSError, ValueError):
            return False
    return False


def _glob_hit(name: list, pattern: list) -> bool:
    return len(name) == len(pattern) and all(fnmatch.fnmatchcase(n, p) for n, p in zip(name, pattern))


def _named(text: str, home: Optional[Path], workdir: Any = None, session: Any = None, shell: bool = False
           ) -> set:
    """The kinds of guarded place (_PLACES) a command or code names."""
    if home is None:
        return _named_once(text, None, workdir, str(Path.home()))
    homes = _user_homes(home)
    if not any(sign in f"{text} {workdir} {session}" for sign in ("~", "HOME")):
        homes = homes[:1]  # nothing here is read from a user's home
    return set().union(*(_named_once(text, Path(home), workdir, user_home, session, shell) for user_home in homes))


def _named_once(text: str, home: Optional[Path], workdir: Any, user_home: str, session: Any = None,
                shell: bool = False) -> set:
    flat = text.translate(_QUOTES)
    if home is None:
        low = flat.lower()
        return {kind for kind, hit in (
            ("code", str(PLUGIN_ROOT).lower() in low), ("data", any(f in low for f in _DATA_FOLDERS)),
            ("settings", any(n in low for n in _SETTINGS_FILES))) if hit}
    home = Path(home)
    targets = _Targets(home)
    readable = not shell or _names_readable(text, scripts=False)
    start = _start_folder(text, workdir or session, home, user_home) if readable else ""
    shell_start = _start_folder(text, workdir or session, home, user_home, _CD_RE) if shell and readable else ""
    found = _replaced_kinds(text, home, user_home, shell_start, targets) if shell else set()
    moves = bool(_MOVE_RE.search(text))
    if shell and not (workdir or moves or any(h in text.lower() for h in _HINTS)):
        return found
    written = _written_only(text) if shell else None
    if written is not None:
        text, flat = written, written.translate(_QUOTES)
    own = start if (workdir or moves) else ""
    words = _words(_expand_vars(flat, home, user_home), user_home) | ({own} if own else set())
    plain = {w for w in words if not _GLOB_CHARS.intersection(w)}
    variants = {w: _variants(Path(w)) for w in plain if os.path.isabs(w)}
    named_folders = set().union(*variants.values())
    starts = _variants(Path(start)) if start else set()
    below = _Folders(named_folders, targets)
    at_start = _spellings(Path(own)) if own else set()
    hints = (PLUGIN_DIR, PLUGIN_ROOT.name.lower())

    made: dict = {}
    for part in _pipeline(text) or []:
        for arg in part[1:]:
            key = os.path.normpath(_expand(arg, home, user_home)).lower()
            made[key] = made.get(key, True) and part[0].rpartition("/")[2] == "mkdir"
    only_made = {k for k, v in made.items() if v}

    def holder(spellings: set) -> bool:
        return bool(spellings & targets.holders) and not spellings & at_start and not spellings & only_made

    for word in words:
        low = os.path.normpath(word).lower()
        if word not in plain:
            above, rest = ([""], word) if os.path.isabs(word) else below.above(word)
            for pattern in [os.path.join(b, rest) for b in above] + [os.path.join(s, word) for s in starts]:
                found |= targets.glob(os.path.normpath(pattern).lower())
            if not start and not os.path.isabs(word):
                tail = "*/" + low.replace("../", "")
                found |= {"settings"} if any(fnmatch.fnmatchcase(f, tail) for f in targets.files) else set()
            continue
        if word in variants:
            path = Path(word)
            spellings = {v.lower() for v in variants[word]}
            found |= targets.kinds({str(path)} | variants[word]) | ({"holder"} if holder(spellings) else set())
            continue
        first = low.split("/", 1)[0]
        if not (os.path.basename(low) in _SETTINGS_FILES or any(h in low for h in hints)
                or first in ("plugin-data", "plugins") or set(low.split("/")) <= {".", ".."}):
            continue
        places = below.places(word)
        tail = "/" + low.replace("../", "")
        found |= targets.kinds(places)
        for path in (Path(os.path.join(s, word)) for s in starts):
            found |= targets.kinds({str(path)} | _variants(path))
        found.update(kind for kind, hit in (
            ("data", not start and _relative_data(word)),
            ("settings", not start and any(f.endswith(tail) for f in targets.files)),
            ("holder", any(holder({p.lower()}) for p in places))) if hit)
    return found


_REMOVERS = frozenset({"rm", "rmdir", "unlink", "shred"})
_WRAPPERS = frozenset({"sudo", "doas", "env", "nice", "nohup", "time", "command", "builtin", "exec"})
_ASSIGNMENT_RE = re.compile(r"[A-Za-z_]\w*=")
_FIND_ACTIONS = frozenset({"-delete", "-exec", "-execdir", "-ok", "-okdir"})
_XARGS_VALUED = frozenset({"-I", "-n", "-P", "-L", "-l", "-s", "-d", "-E", "-e", "-a", "-j", "--arg-file",
                           "--delimiter", "--max-args", "--max-procs", "--max-lines", "--max-chars", "--jobs"})


def _commands(command: str) -> Optional[list]:
    text = _HARMLESS_REDIRECT_RE.sub(" ", command).replace("\n", " ; ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    parts, words, skip = [], [], False
    for token in tokens:
        if skip:
            skip = False
        elif token and _SHELL_OPERATORS.issuperset(token):
            skip = bool(set(token) & set("<>"))
            if not skip:
                parts.append(words)
                words = []
        else:
            words.append(token)
    parts.append(words)
    out = []
    for words in parts:
        while words and (_ASSIGNMENT_RE.match(words[0]) or words[0].rpartition("/")[2] in _WRAPPERS):
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[1:]
        if words:
            out.append(words)
    return out


def _replaced(command: str) -> "tuple[list, bool]":
    out, here = [], False
    for words in _commands(command) or []:
        name, args = words[0].rpartition("/")[2], words[1:]
        plain = [a for a in args if not a.startswith("-") or a == "-"]
        if name in ("xargs", "parallel"):
            inner = _xargs_command(args)
            if inner and not _part_reads(inner):
                out += [(w, None) for part in _commands(command) or [] for w in part[1:] if not w.startswith("-")]
        elif name in _REMOVERS:
            out += [(w, None) for w in plain]
        elif name in ("cp", "mv", "ln", "install"):
            out += _copied(name, args)
        elif name == "rsync" and len(plain) >= 2:
            out.append((plain[-1], None))
        elif name == "tar" and _tar_extracts(args):
            folder = _option_value(args, ("-C", "--directory"))
            here = here or folder is None
            out += [(folder, None)] if folder else []
        elif name == "unzip" and not {"-l", "-t", "-v", "-Z"} & set(args):
            folder = _option_value(args, ("-d",))
            here = here or folder is None
            out += [(folder, None)] if folder else []
        elif name == "find" and _FIND_ACTIONS & set(args):
            paths = list(itertools.takewhile(lambda a: not a.startswith(("-", "(", "!", ")")), args))
            out += [(p, _find_names(args)) for p in paths or ["."]]
    return out, here


def _xargs_command(args: list) -> list:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in _XARGS_VALUED else 1
    return args[i:]


def _copied(name: str, args: list) -> list:
    folder = _option_value(args, ("-t", "--target-directory"))
    plain, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg in ("-t", "--target-directory", "-S", "--suffix", "-m", "--mode", "-o", "--owner", "-g", "--group"):
            skip = True
        elif not arg.startswith("-") or arg == "-":
            plain.append(arg)
    if folder is None:
        if len(plain) < 2:
            return []
        folder, sources = plain[-1], plain[:-1]
    else:
        sources = plain
    flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    whole = name == "cp" and (bool(set(flags) & set("rRa")) or "--recursive" in args or "--archive" in args)
    whole = whole or any(_GLOB_CHARS.intersection(s) for s in sources)
    out = [(s, None) for s in sources] if name == "mv" else []
    names = None if whole else tuple(os.path.basename(s.rstrip("/")) or s for s in sources)
    return out + [(folder, names)]


def _option_value(args: list, options: tuple) -> Optional[str]:
    value = None
    for i, arg in enumerate(args):
        if arg in options and i + 1 < len(args):
            value = args[i + 1]
        for option in options:
            if option.startswith("--") and arg.startswith(option + "="):
                value = arg.split("=", 1)[1]
    return value


def _tar_extracts(args: list) -> bool:
    first = args[0] if args else ""
    return (("x" in first and not first.startswith("-"))
            or any(a.startswith("-") and not a.startswith("--") and "x" in a for a in args)
            or bool({"--extract", "--get"} & set(args)))


class _OnlyNamed(tuple):
    pass


def _find_names(args: list) -> "Optional[_OnlyNamed]":
    if {"-o", "-or", "!", "-not", "-path", "-wholename", "-regex", "-iregex", "-ipath"} & set(args):
        return None
    names = [args[i + 1].lower() for i, a in enumerate(args[:-1]) if a in ("-name", "-iname")]
    return _OnlyNamed(names) if names else None


def _replaced_kinds(command: str, home: Path, user_home: str, start: str, targets: _Targets) -> set:
    replaced, here = _replaced(command)
    named = {w for w in _words(_expand_vars(command.translate(_QUOTES), home, user_home), user_home)
             if os.path.isabs(w) and not _GLOB_CHARS.intersection(w)}
    below = _Folders(set().union(*(_variants(Path(b)) for b in ([start] if start else named))), targets)
    found = targets.at(start) if here and start else set()
    for word, names in replaced:
        word = _expand(word, home, user_home)
        relative = not os.path.isabs(word)
        if relative and names and not isinstance(names, _OnlyNamed):
            found |= set().union(*(targets.at(p) for n in names for p in below.places(os.path.join(word, n))))
        for place in below.places(word) if relative else [word]:
            place = os.path.normpath(place)
            if isinstance(names, _OnlyNamed):
                guarded = targets.names()
                if any(fnmatch.fnmatchcase(n, pattern) for n in guarded for pattern in names):
                    found |= targets.at(place)
            elif names is None:
                found |= targets.at(place)
            elif os.path.isdir(place) or word.endswith("/"):
                found |= set().union(*(targets.at(os.path.join(place, n)) for n in names))
            else:
                found |= targets.at(place)
    return found


def _names_settings_key(lowered: str, tool_name: str) -> bool:
    return (any(key in lowered for key in _SETTINGS_KEYS)
            and (tool_name != "terminal" or any(name in lowered for name in _SETTINGS_FILES)))


def _hermes_changes_here(lowered: str, home: Optional[Path]) -> list:
    """The verbs of the `hermes` calls that change this profile's settings or this plugin."""
    verbs = []
    here = profile_mod.current_name(home) if home is not None else ""
    for m in _HERMES_CALL_RE.finditer(lowered):
        prof = _PROFILE_FLAG_RE.search(m.group("flags"))
        if here and prof and prof.group(1) != here:
            continue
        args = m.group("plugin")
        if args is not None:
            names = [a for a in args.split() if not a.startswith("-")]
            if args.split()[:1] == ["--help"] or names and not any(PLUGIN_DIR in a for a in names):
                continue
        verbs.append(" ".join(lowered[m.end("flags"):m.end() if args is None else m.start("plugin")].split()))
    return verbs + (["many flags"] if _HERMES_MANY_FLAGS_RE.search(lowered) else [])


_HERMES_VALUED = frozenset({"-p", "--profile", "-m", "--model", "--provider", "--reasoning", "-t", "--toolsets", "-s", "--skills",
                            "-r", "--resume", "-c", "--continue", "-z", "--oneshot", "--in", "--usage-file", "--cpu-profile"})
_RUNNERS = _WRAPPERS | {"timeout", "stdbuf", "setsid", "ionice", "watch", "flock", "xargs", "parallel", "uv", "uvx", "poetry", "run",
                        "eval", "tool"}


def _hermes_unread(words: list, here: str) -> bool:
    """Whether one command may change Hermes settings through a word that only the shell can read."""
    unread = shelltext.UNREAD
    words = [w.lower() for w in words]
    if not any(unread in w or w in ("xargs", "parallel", "{}") for w in words) or ("--help" in words and "--" not in words):
        return False
    fed = {"xargs", "parallel"} & {w.rpartition("/")[2] for w in words}
    if words[0] == "find" or fed:
        words = [w.replace("{}", unread) for w in words]
        start = next((i for i, w in enumerate(words) if w in _FIND_ACTIONS), -1)
        words = words[start + 1:]
    known, before, at = False, "", len(words)
    for i, word in enumerate(words):
        if _ASSIGNMENT_RE.match(word):
            continue
        name = word.rpartition("/")[2]
        known = name.replace(unread, "") == "hermes" or (before == "-m" and word.startswith("hermes_cli"))
        if known or (unread in name and not word.startswith("-") and not before.startswith("-")):
            at = i + 1
            break
        if not (name in _RUNNERS or name in _SHELL_WORDS or word.startswith("-") or before.startswith("-")
                or name.startswith("python") or re.fullmatch(r"[\d.]+[smhd]?", word)):
            return False
        if name in _READERS or name in _SUBCOMMAND_READERS:
            return False
        before = word
    rest = words[at:] + ([unread] if fed else [])
    while rest and rest[0].startswith("-"):
        flag, _, value = rest.pop(0).partition("=")
        value = rest.pop(0) if flag in _HERMES_VALUED and not value and rest else value
        if flag in ("-p", "--profile") and here and value and unread not in value and value != here:
            return False
    rest = [w for w in rest if not w.startswith("-")]
    verb, sub, names = (rest + ["", ""])[0], (rest + ["", ""])[1], rest[2:]
    if unread in verb or (unread in sub and verb in ("config", "plugins")):
        return known
    if verb == "config":
        return sub in ("set", "unset", "edit", "migrate", "reset")
    return (verb == "plugins" and bool(re.fullmatch(_PLUGIN_VERBS, sub))
            and (not names or any(unread in n or PLUGIN_DIR in n for n in names)))


def _pipeline(command: str) -> Optional[list]:
    text = _HARMLESS_REDIRECT_RE.sub(" ", command).replace("\n", " ; ")
    if "`" in text or "$(" in text:
        return None
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    parts: list = [[]]
    for token in tokens:
        if not _SHELL_OPERATORS.issuperset(token):
            parts[-1].append(token)
        elif _SHELL_OPERATORS.intersection(token) - {"|", ";", "&"}:
            return None
        else:
            parts.append([])
    return [p for p in parts if p]


def _subcommand(args: list, valued: frozenset) -> str:
    skip = False
    for arg in args:
        if skip or arg.startswith("-"):
            skip = not skip and arg in valued
            continue
        return arg
    return ""


def _long_writes(args: list, longs: tuple) -> bool:
    for arg in args:
        if arg.startswith("--") and len(arg) > 2:
            given = arg[2:].split("=", 1)[0]
            if any(option.startswith(given) for option in longs):
                return True
    return False


def _part_reads(words: list) -> bool:
    name, args = words[0].rpartition("/")[2], words[1:]
    if name == "hermes":
        call = " ".join(["hermes", *args]).lower()
        return bool(_HERMES_READ_RE.match(call)) or ("--help" in args and "--" not in args)
    if name == "docker" and args[:1] == ["compose"]:
        name, args = "docker-compose", args[1:]
    if name in _SUBCOMMAND_READERS:
        valued, subcommands, writes = _SUBCOMMAND_READERS[name]
        if _subcommand(args, valued) not in subcommands:
            return False
    elif name in _READERS:
        writes = _READERS[name]
    else:
        return False
    if _long_writes(args, _LONG_WRITERS.get(name, ())):
        return False
    return writes is None or not any(writes.fullmatch(arg) for arg in args)


def _only_reads(command: str) -> bool:
    parts = _pipeline(command)
    return parts is not None and all(_part_reads(words) for words in parts)


_CP_FLAGS = frozenset("RrpfinvuxLHT")
_CP_LONG = frozenset({"--recursive", "--force", "--verbose", "--update", "--no-clobber", "--interactive",
                      "--dereference", "--parents", "--preserve", "--one-file-system"})
_TAR_FLAGS = frozenset("czjJvp")
_TAR_LONG = frozenset({"--create", "--gzip", "--bzip2", "--xz", "--zstd", "--verbose", "--exclude-vcs"})


def _cp_written(args: list) -> Optional[list]:
    plain = []
    for arg in args:
        if arg.startswith("--") and len(arg) > 2:
            if arg not in _CP_LONG and not arg.startswith(("--preserve=", "--no-preserve=")):
                return None
        elif arg.startswith("-") and len(arg) > 1:
            if not set(arg[1:]) <= _CP_FLAGS:
                return None
        else:
            plain.append(arg)
    flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    recursive = bool(set(flags) & set("rR")) or "--recursive" in args
    if recursive and "L" not in flags and "--dereference" not in args:
        return None
    return [plain[-1]] if len(plain) >= 2 else None


def _tar_written(args: list) -> Optional[list]:
    args, archive, create = list(args), None, False
    if args and not args[0].startswith("-"):
        letters = args.pop(0)
        if not set(letters) <= _TAR_FLAGS | {"f"} or letters.count("f") > 1:
            return None
        create = "c" in letters
        if "f" in letters:
            if not args:
                return None
            archive = args.pop(0)
    while args:
        arg = args.pop(0)
        if arg in ("-C", "--directory", "-f", "--file"):
            if not args:
                return None
            value = args.pop(0)
            archive = value if arg in ("-f", "--file") else archive
        elif arg.startswith("--file="):
            archive = arg.split("=", 1)[1]
        elif arg.startswith(("--directory=", "--exclude=")) or arg in _TAR_LONG:
            create = create or arg == "--create"
        elif arg.startswith("-") and len(arg) > 1 and not arg.startswith("--"):
            letters = arg[1:]
            if not set(letters) <= _TAR_FLAGS | {"f"} or ("f" in letters and not letters.endswith("f")):
                return None
            create = create or "c" in letters
            if letters.endswith("f"):
                if not args:
                    return None
                archive = args.pop(0)
        elif arg.startswith("-"):
            return None
    if not create or archive is None:
        return None
    return [] if archive == "-" else [archive]


def _written_only(command: str) -> Optional[str]:
    parts = _pipeline(command)
    if not parts or len(parts) != 1:
        return None
    words = parts[0]
    name = words[0].rpartition("/")[2]
    written = _cp_written(words[1:]) if name == "cp" else _tar_written(words[1:]) if name == "tar" else None
    return None if written is None else " ".join(shlex.quote(w) for w in written)


_FOLDER_UNSEEN = frozenset({"source", ".", "eval", "exec", "alias"})
_SHELL_WORDS = frozenset({"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "for", "case", "esac",
                          "select", "function", "time", "!", "{", "}"})
_PLAIN_NAME_RE = re.compile(r"[\w./+:@%\[-]+")


def _raw_words(command: str) -> Optional[list]:
    out, word, quote, i = [], "", "", 0
    text = command
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'" and i + 1 < len(text):
            word, i = word + text[i:i + 2], i + 2
            continue
        if quote:
            quote = "" if c == quote else quote
            word += c
        elif c in "'\"":
            quote, word = c, word + c
        elif c.isspace() or c in _SHELL_OPERATORS:
            out += [word] if word else []
            out += [c] if c == "\n" or c in _SHELL_OPERATORS else []
            word = ""
        else:
            word += c
        i += 1
    return None if quote else out + ([word] if word else [])


def _names_readable(command: str, scripts: bool = True) -> bool:
    words = _raw_words(command)
    if words is None:
        return False
    first = True
    for word in words:
        if word in _SHELL_OPERATORS or word == "\n":
            first = word not in "<>"
        elif first and not (_ASSIGNMENT_RE.match(word) or word in _SHELL_WORDS):
            if not _PLAIN_NAME_RE.fullmatch(word) or (scripts and word in _FOLDER_UNSEEN):
                return False
            first = False
    return True


class SessionFolders:
    """Tracks the shell's working folder per session when ``session_cwd`` is supplied."""
    LIMIT = 256

    def __init__(self, session_cwd: Optional[Callable[[], str]] = None) -> None:
        self._session_cwd = session_cwd
        self._seen: dict = {}
        self._lock = threading.Lock()

    def where(self, key: str) -> Optional[frozenset]:
        with self._lock:
            if key in self._seen:
                return self._seen[key]
        if self._session_cwd is None:
            return None
        try:
            folder = str(self._session_cwd() or "").strip()
        except Exception:
            return None
        return frozenset({os.path.normpath(folder)}) if os.path.isabs(folder) else None

    def forget(self, key: str) -> None:
        with self._lock:
            self._seen.pop(key, None)

    def follow(self, key: str, tool_name: str, args: Any, home: Optional[Path]) -> None:
        if not key or tool_name != "terminal" or not isinstance(args, dict):
            return
        if args.get("workdir"):
            return
        command = shelltext.joined(str(args.get("command") or ""))
        readable = _names_readable(command, scripts=True)
        if readable and not _CD_RE.search(command):
            return
        before = self.where(key)
        after: Optional[frozenset] = None
        if readable and before is not None and home is not None:
            moves = {(folder, _start_folder(command, folder, Path(home), user_home, _CD_RE))
                     for folder in before for user_home in _user_homes(home)}
            if all(target for _, target in moves):
                after = frozenset().union(*({target} if os.path.isdir(target) and os.access(target, os.X_OK)
                                            else {folder, target} for folder, target in moves))
        with self._lock:
            self._seen.pop(key, None)
            self._seen[key] = after
            while len(self._seen) > self.LIMIT:
                self._seen.pop(next(iter(self._seen)))


# The headers Hermes' own patch parser accepts (tools/builtin/files/v4a.py): at the start of a line, spaces optional.
_PATCH_FILE_RE = re.compile(r"\*\*\*\s*(Update|Add|Delete)\s+File:\s*(.+)")
_PATCH_MOVE_RE = re.compile(r"^\*\*\*\s*Move\s+File:\s*", re.M)
_PATCH_HEADER_RE = re.compile(r"\*\*\*\s*(?:(?:Update|Add|Delete|Move)\s+File|Move\s+to)\b", re.I)
_SPACE_RE = re.compile(r"\s*")


def _moved_files(text: str) -> "tuple[list, int]":
    """(from, to) of every Move header, and how many have no readable target. Hermes puts a header whose `->` or target
    stands on a later line onto one line before it parses, so it is read across lines here."""
    def line_end(at: int) -> int:
        end = text.find("\n", at)
        return len(text) if end < 0 else end

    moves, unread = [], 0
    for header in _PATCH_MOVE_RE.finditer(text):
        start, end = header.end(), line_end(header.end())
        arrow = text.find("->", start + 1, end)
        if arrow < 0:
            arrow = _SPACE_RE.match(text, end).end()
        source, target = text[start:min(arrow, end)].strip(), ""
        if text.startswith("->", arrow):
            at = _SPACE_RE.match(text, arrow + 2).end()
            target = text[at:line_end(at)].strip()
        if source and target and not any(n.startswith("***") for n in (source, target)):
            moves.append((source, target))
        else:
            unread += 1
    return moves, unread


def _patched(text: str) -> "tuple[list, bool]":
    """(what happens, file) for every file a patch text names, and whether it has a header that cannot be read."""
    moves, unread = _moved_files(text)
    found = [place for source, target in moves for place in (("moves", source), ("replaces", target))]
    for line in text.split("\n"):
        header = _PATCH_FILE_RE.match(line)
        if header and header.group(2).strip():
            found.append(("deletes" if header.group(1) == "Delete" else "edits", header.group(2).strip()))
        elif _PATCH_HEADER_RE.match(line) and not _PATCH_MOVE_RE.match(line):
            unread += 1
    return found, bool(unread)


def _edits(args: dict) -> "tuple[list, bool]":
    """_patched for a whole write_file or patch call: its `path` and its patch text."""
    found, unread = _patched(str(args.get("patch") or ""))
    return ([("edits", str(args["path"]))] if args.get("path") else []) + found, unread


def _edited_files(args: dict) -> list:
    return [name for _, name in _edits(args)[0]]


def _listed(parts: list, most: int = 5) -> str:
    parts = list(dict.fromkeys(parts))
    more = len(parts) - most
    if more > 0:
        return f"{', '.join(parts[:most])} and {more} more"
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def _guarded_file(raw: str, path: Path, home: Optional[Path]) -> Optional[str]:
    if _is_plugin_code(path, home):
        return f"WPBrücke's own code ({raw})"
    if _is_plugin_data(path, home):
        return f"WPBrücke's site files or desk ({raw})"
    names = set(_SETTINGS_FILES)
    if home is not None and path.is_absolute():
        if _spellings(path) & set().union(*(_spellings(home / n) for n in names)):
            return str(path)
        return None
    return raw if path.name in names else None


def _hermes_settings(text: str, verbs: list, home: Optional[Path]) -> str:
    """The verbs, and which settings `hermes config set` changes. A name this profile's config does not hold may be anything, so
    it is not repeated; a value only when it is a plain switch."""
    try:
        config = profile_mod.read_config(home) if home is not None else {}
    except Exception:
        config = {}
    named = []
    for name, value in _CONFIG_SET_RE.findall(text):
        at: Any = config
        for part in name.split("."):
            at = at.get(part) if isinstance(at, dict) else None
        known = at is not None or name.startswith(("approvals.", f"plugins.entries.{PLUGIN_DIR}."))
        named.append((f"{name} to {value}" if value else name) if known else "a setting that is not in this profile's config yet")
    named.sort(key=lambda name: not name.startswith("approvals."))
    named += [verb for verb in verbs if verb not in ("config set", "config unset")]
    return f" ({_listed(named)})" if named else ""


def settings_touch(tool_name: str, args: Any, home: Optional[Path], *,
                   cwds: Optional[frozenset] = None) -> Optional[str]:
    """What a tool call would change in this profile's guardrails, or None."""
    if tool_name not in GUARDED_TOOLS or not isinstance(args, dict):
        return None
    if tool_name in ("write_file", "patch"):
        files, unread = _edits(args)
        if str(args.get("patch") or "").strip() and not files:
            return "edits files with a patch text that names no file"
        hits = []
        for (does, raw), user_home in itertools.product(files, _user_homes(home)):
            path = Path(_tilde(raw, user_home))
            places = [path] if path.is_absolute() or not cwds else [Path(c) / path for c in sorted(cwds)]
            place = next(filter(None, (_guarded_file(raw, p, home) for p in places)), None)
            hits += [f"{does} {place}"] if place else []
        if unread:
            hits.insert(0, "has a patch header that WPBrücke cannot read")
        return _listed(hits) if hits else None
    text = str(args.get("command") or args.get("code") or "")
    if tool_name != "terminal":
        listed = re.sub(r"""["',\[\]()\s]+""", " ", _PROMPT_RE.sub(r"\1_", text))  # ["hermes", "plugins", ...] as plain words
        return _listed(_touched(tool_name, text, args, home, cwds, listed)) or None
    # What this shell reads; then what another shell reads that gets the text on, or with Windows line ends.
    read = shelltext.joined(text)
    calls = shelltext.commands(read)
    here = profile_mod.current_name(home) if home is not None else ""
    unread = any(_hermes_unread(words, here) for words in calls)
    if not unread and _only_reads(read):
        return None
    spoken = " ;\n".join(" ".join(_without_prompt(words)) for words in calls)
    hits = [hit for t in dict.fromkeys((read, text.replace("\\\n", ""), text.replace("\\\r\n", "").replace("\\\n", "")))
            for hit in _touched(tool_name, t, args, home, cwds, spoken)]
    if unread:
        hits.append("runs a hermes command with a part that WPBrücke cannot read")
    return _listed(hits) if hits else None


# What `hermes -z` is asked, in code: a text and no verb
_PROMPT_RE = re.compile(r"""(["'](?:-z|--oneshot)["']\s*,\s*)(?:"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')""")
_THROUGH_HERMES = "changes Hermes settings through the hermes command"


def _without_prompt(words: list) -> list:
    """The words of a command without what `hermes -z` is asked, which is a text and no verb."""
    out, named, before = [], False, ""
    for word in words:
        out.append("_" if named and before in ("-z", "--oneshot") else word)
        named, before = named or word.rpartition("/")[2] == "hermes", word
    return out


def _touched(tool_name: str, text: str, args: dict, home: Optional[Path], cwds: Optional[frozenset], spoken: str = "") -> list:
    """What a command or code would change; ``spoken`` holds its commands as plain words."""
    workdir = args.get("workdir") if tool_name == "terminal" else None
    shell = tool_name == "terminal"
    written = _written_only(text) if shell else None
    lowered = (text if written is None else written).lower()
    sessions = sorted(cwds) if cwds and not workdir else [None]
    found = set().union(*(_named(text, home, workdir, session, shell) for session in sessions))
    if _names_settings_key(lowered, tool_name):
        found.add("settings")
    hits = [f"runs a command that can change {_listed([_PLACES[k] for k in _PLACES if k in found])}"] if found else []
    calls = {t: _hermes_changes_here(t.lower(), home) for t in (spoken, text) if "hermes" in t.lower()}
    if any(calls.values()):
        said = "\n".join(t for t, verbs in calls.items() if verbs)
        hits.append(f"{_THROUGH_HERMES}{_hermes_settings(said, sum(calls.values(), []), home)}")
    return hits + [_ROUTES[next(filter(None, groups))] for groups in _PAGE_ROUTE_RE.findall(lowered)]


def _scrub_env_assign(m: "re.Match") -> str:
    val = m.group(2)
    if val and val[0] in "\"'" and len(val) >= 2 and val[-1] == val[0]:
        return m.group(1) + val[0] + redact_mod.MASK + val[0]
    return m.group(1) + redact_mod.MASK


def _call_excerpt(tool_name: str, args: Any, get_secret: Optional[Callable[[str], Optional[str]]] = None,
                  limit: int = 180) -> str:
    """A compact, secret-scrubbed excerpt of the command/path/code that triggered the guard."""
    given = args if isinstance(args, dict) else {}
    raw = str(" ".join(_edited_files(given)) if tool_name in ("write_file", "patch")
              else given.get("command") if tool_name == "terminal"
              else given.get("code") or "")
    return _clean(raw, get_secret, limit, "[excerpt unavailable]") if raw else ""


def _clean(raw: str, get_secret: Optional[Callable[[str], Optional[str]]], limit: int, failed: str = "") -> str:
    """``raw`` on one line, without secrets."""
    try:
        known = redact_mod.known_secrets(get_secret)
        scrubbed = redact_mod.scrub_text(raw, known, previews=False)
        scrubbed = _ENV_SECRET_RE.sub(_scrub_env_assign, scrubbed)
    except Exception:
        return failed
    compact = re.sub(r"\s+", " ", scrubbed).strip()
    return compact if len(compact) <= limit else compact[:limit - 1].rstrip() + "…"


def make_settings_guard(run_context: Callable[[], Any], enabled_here: Callable[[], bool],
                        home: Callable[[], Optional[Path]],
                        session_cwd: Optional[Callable[[], str]] = None,
                        get_secret: Optional[Callable[[str], Optional[str]]] = None):
    """Hermes skips a hook that raises, so nothing here may raise: a check that fails asks, and a run
    context that cannot be read counts as unattended."""
    folders = SessionFolders(session_cwd)

    def wpbruecke_settings_guard(tool_name: str = "", args: Any = None, session_id: str = "", task_id: str = "",
                                 **_: Any):
        if tool_name not in GUARDED_TOOLS:
            return None
        try:
            here = home()
        except Exception:
            here = None
        key = str(task_id or session_id or "")
        try:
            what = settings_touch(tool_name, args, here, cwds=folders.where(key) if key else None)
        except _TooManyPlaces:
            what = "names more folders and files than WPBrücke's settings guard can check"
        except Exception:
            what = "could not be checked by WPBrücke's settings guard"
        try:
            folders.follow(key, tool_name, args, here)
        except Exception:
            folders.forget(key)
        if not what:
            return None
        try:
            if not enabled_here():
                return None
        except Exception:
            pass  # fail closed: keep the guard on
        excerpt = _call_excerpt(tool_name, args, get_secret=get_secret)
        what = _clean(what, get_secret, 1200) or "touches a guarded file whose name cannot be shown"
        try:
            reason = run_context().unattended_reason()
        except Exception:
            reason = "WPBrücke could not verify whether a person is present"
        if reason:
            detail = f" ({tool_name}: {excerpt})" if excerpt else ""
            return block("guardrail", f"This call {what}{detail}, which can change WPBrücke's own rules, and "
                                      f"{reason}, so no one can approve it.")
        given = args if isinstance(args, dict) else {}
        subject = str("\n".join(_edited_files(given)) or given.get("patch") or given.get("command")
                      or given.get("code") or "")
        digest = hashlib.sha256(subject.encode("utf-8")).hexdigest()[:12]
        trigger = f"\nTriggered by {tool_name}: {excerpt}" if excerpt else ""
        return {"action": "approve", "rule_key": f"{RULE_NS}settings:{tool_name}:{digest}",
                "message": (f"This call {what}.{trigger}\n"
                            "That can change WPBrücke's guardrails (a site's access level, automations, "
                            "which password a site uses). Approve only if you asked for it.")}
    return wpbruecke_settings_guard
