"""The connector's PHP, run: tests/php/run.sh lints it and drives stage, review, Apply, Undo and the route
permissions over a stub WordPress, on every PHP this machine has."""
from __future__ import annotations

import subprocess
import warnings

import pytest
from wpb_fakes import ROOT, php_commands

RUN = ROOT / "tests" / "php" / "run.sh"


def test_the_connector_php_tests_pass_on_every_php_here():
    commands = php_commands()
    if not commands:
        why = ("CONNECTOR PHP NOT TESTED: no PHP on this machine. Put php on PATH, set WPB_PHP to a PHP binary, or run "
               'docker run --rm -v "$PWD:/w" -w /w php:7.4-cli-alpine sh tests/php/run.sh')
        warnings.warn(why, stacklevel=1)
        pytest.skip(why)
    for php in commands:
        out = subprocess.run(["sh", str(RUN), *php], capture_output=True, text=True, timeout=300)
        assert out.returncode == 0, out.stdout[-6000:] + out.stderr[-2000:]
        assert "test-changeset.php" in out.stdout and "test-routes.php" in out.stdout
