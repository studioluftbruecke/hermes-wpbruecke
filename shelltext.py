"""How a shell reads the text of a command: which lines it joins, and which words each command gets.

For the settings guard only. It runs nothing and looks nothing up: a part whose value only the shell knows
(a variable, a substitution, a file name pattern) becomes ``UNREAD`` inside its word.
"""
from __future__ import annotations

import re

UNREAD = "\0"
MAX_DEPTH = 6
MAX_BRACES = 64
SHELLS = frozenset({"sh", "bash", "dash", "zsh", "ksh", "ash", "eval", "source", "."})
_PLAIN_RE = re.compile(r"[^\s\\'\"`$#;&|<>(){},*?\[]+")
_IFS_RE = re.compile(r"\$(?:IFS(?!\w)|\{IFS[^}]*\})")
_NAME_RE = re.compile(r"\$(?:\w+|[@*#?$!-])")
_HEREDOC_RE = re.compile(r"<<(-?)[ \t]*((?:\\.|'[^'\n]*'|\"[^\"\n]*\"|[^\s;&|<>()'\"\\])+)")
_RUNS_RE = re.compile(r"\\[\s\S]|`|\$\(")
_OPEN, _COMMA, _CLOSE = "\1", "\2", "\3"  # unquoted { , }
_BRACES_RE = re.compile("\1([^\1\3]*)\3")
_BACK = str.maketrans({_OPEN: "{", _COMMA: ",", _CLOSE: "}"})


class TooDeep(Exception):
    """More commands inside commands than this follows."""


class _Reader:
    def __init__(self, text: str, depth: int) -> None:
        self.text, self.depth = text, depth
        self.cuts: list = []      # where a backslash and a line break stand that the shell takes out
        self.commands: list = []  # the words of every command, substitutions and scripts for a shell included

    def _inner(self, script: str) -> None:
        self.commands += _read(script, self.depth + 1).commands

    def _quoted(self, i: int) -> "tuple[str, int]":
        """The text of a double-quoted part that starts after ``i``, and the place behind it."""
        text, out = self.text, []
        while i < len(text) and text[i] != '"':
            c = text[i]
            if c == "\\" and i + 1 < len(text):
                if text[i + 1] == "\n":
                    self.cuts.append(i)
                else:
                    out.append(text[i + 1] if text[i + 1] in '"\\$`' else text[i:i + 2])
                i += 2
            elif c == "`" or c == "$":
                part, i = self._value(i)
                out.append(part)
            else:
                m = re.compile(r'[^"\\$`]+|\\').match(text, i)
                out.append(m.group())
                i = m.end()
        return "".join(out), i + 1

    def _value(self, i: int) -> "tuple[str, int]":
        """What stands for the ``$...`` or backquoted part at ``i``."""
        text = self.text
        if text[i] == "`" or text.startswith("$(", i):
            if self.depth >= MAX_DEPTH:
                raise TooDeep
            self.depth += 1
            i = self.read(i + 1, "`") if text[i] == "`" else self.read(i + 2, ")")
            self.depth -= 1
            return UNREAD, i
        if text.startswith("${", i):
            level = 0
            for m in re.compile(r"\\.|[{}]", re.S).finditer(text, i):
                level += {"{": 1, "}": -1}.get(m.group(), 0)
                if not level and m.group() == "}":
                    return UNREAD, m.end()
            return UNREAD, len(text)
        m = _NAME_RE.match(text, i)
        return (UNREAD, m.end()) if m else ("$", i + 1)

    def _substitutions(self, body: str) -> None:
        """The commands the shell runs to fill in a text block; quotes mean nothing in there."""
        inner, i = _Reader(body, self.depth), 0
        while m := _RUNS_RE.search(body, i):
            i = m.end() if m.group()[0] == "\\" else inner._value(m.start())[1]
        self.commands += inner.commands

    def _heredocs(self, i: int, waiting: list, line: list) -> int:
        """Step over the bodies that begin at ``i``."""
        text = self.text
        for tabs, mark in waiting:
            quoted = bool(re.search(r"['\"\\]", mark))
            mark, start = re.sub(r"['\"\\]", "", mark), i
            while i < len(text):
                end = text.find("\n", i)
                end = len(text) if end < 0 else end
                line = text[i:end]
                if (line.lstrip("\t") if tabs else line) == mark:
                    break
                i = end + 1
            body = text[start:i]
            if not quoted:
                self.cuts += [start + m.start() for m in re.finditer(r"\\[\s\S]", body) if m.group() == "\\\n"]
                self._substitutions(body)
            if any(SHELLS.intersection(w.rpartition("/")[2] for w in words) for words in line):
                self._inner(body)
            i = min(i + len(mark) + (len(text[i:]) - len(text[i:].lstrip("\t")) if tabs else 0) + 1, len(text))
        return i

    def read(self, i: int = 0, until: str = "") -> int:
        """Read commands from ``i`` up to the closing ``until``; the place behind it."""
        text = self.text
        words: list = []
        word, target, waiting = None, False, []  # target: the next word is where a redirection goes
        level, line = 0, len(self.commands)

        def add(part: str) -> None:
            nonlocal word
            word = [part] if word is None else word + [part] if len(word) < 8 else ["".join(word) + part]

        def end_word() -> None:
            nonlocal word, target
            if word is not None:
                if not target:
                    words.extend(_expanded("".join(word)))
                word, target = None, False

        def end_command() -> None:
            nonlocal target
            end_word()
            target = False
            if words:
                self.commands.append(list(words))
                for w in [" ".join(words[1:])] if words[0] == "eval" else words:
                    if len(w.split(None, 1)) > 1:  # a script for another shell, a remote command, a text
                        self._inner(w)
                words.clear()

        while i < len(text):
            c = text[i]
            if c == until and not level:
                i += 1
                break
            plain = _PLAIN_RE.match(text, i)
            if plain:
                add(plain.group())
                i = plain.end()
            elif c == "\\":
                if text.startswith("\n", i + 1):
                    self.cuts.append(i)
                else:
                    add(text[i + 1:i + 2] or "\\")
                i += 2
            elif c == "'" or text.startswith("$'", i):
                ansi = c == "$"
                m = re.compile(r"\$'((?:\\.|[^'\\])*)'" if ansi else r"'([^']*)'", re.S).match(text, i)
                add(UNREAD if m is None or (ansi and "\\" in m.group(1)) else m.group(1))
                i = m.end() if m else len(text)
            elif c == '"' or text.startswith('$"', i):
                part, i = self._quoted(i + (2 if c == "$" else 1))
                add(part)
            elif c == "$" and _IFS_RE.match(text, i):
                end_word()
                i = _IFS_RE.match(text, i).end()
            elif c in "$`":
                part, i = self._value(i)
                add(part)
            elif c in "{},":
                add({"{": _OPEN, "}": _CLOSE, ",": _COMMA}[c])
                i += 1
            elif c in "*?[":
                add(UNREAD)
                i += 1
            elif c == "#":
                if word is None:
                    end = text.find("\n", i)
                    i = len(text) if end < 0 else end
                else:
                    add(c)
                    i += 1
            elif c == "\n":
                end_command()
                i += 1
                if waiting:
                    i, waiting = self._heredocs(i, waiting, self.commands[line:]), []
                line = len(self.commands)
            elif c.isspace():
                end_word()
                i += 1
            elif c in "<>":
                if word is not None and "".join(word).isdigit():
                    word = None
                end_word()
                heredoc = _HEREDOC_RE.match(text, i) if not text.startswith("<<<", i) else None
                if heredoc:
                    waiting.append((bool(heredoc.group(1)), heredoc.group(2)))
                    i = heredoc.end()
                elif text.startswith("<<<", i):
                    i += 3
                elif text.startswith("(", i + 1):
                    i += 1
                else:
                    target, i = True, i + (2 if text[i + 1:i + 2] in ("&", ">", "|") else 1)
            else:  # ; & | ( )
                if c == "&" and text.startswith(">", i + 1):
                    end_word()
                else:
                    end_command()
                    level += {"(": 1, ")": -1 if level else 0}.get(c, 0)
                i += 1
        end_command()
        return i


def _expanded(word: str) -> list:
    """The words a brace list makes, in order."""
    out, rest = [], [word]
    while rest:
        w = rest.pop(0)
        m = _BRACES_RE.search(w)
        if m is None:
            out.append(w.translate(_BACK))
        elif _COMMA not in m.group(1):
            inner = UNREAD if ".." in m.group(1) else f"{{{m.group(1)}}}"
            rest.insert(0, w[:m.start()] + inner + w[m.end():])
        else:
            rest[:0] = [w[:m.start()] + part + w[m.end():] for part in m.group(1).split(_COMMA)]
        if len(out) + len(rest) > MAX_BRACES:
            return [*out, UNREAD]
    return [w for w in out if w] or [""]


def _read(text: str, depth: int = 0) -> _Reader:
    if depth > MAX_DEPTH:
        raise TooDeep
    reader = _Reader(text, depth)
    reader.read()
    return reader


def commands(text: str) -> list:
    """The words of every command in ``text``."""
    return _read(text).commands


def joined(text: str) -> str:
    """``text`` without the line breaks a shell takes out: after a backslash, but not in single quotes, in a
    comment or in the body of a quoted heredoc."""
    if "\\\n" not in text:
        return text
    out, at = [], 0
    for cut in sorted(set(_read(text).cuts)):
        out.append(text[at:cut])
        at = cut + 2
    return "".join(out) + text[at:]
