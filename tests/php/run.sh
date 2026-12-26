#!/bin/sh
# Lint the connector and run its PHP tests over the stub WordPress in this folder. No WordPress, no
# network, no Composer.
#   sh tests/php/run.sh [php command...]          default: php
#   docker run --rm -v "$PWD:/w" -w /w php:7.4-cli-alpine sh tests/php/run.sh
# Fails on a syntax error, a failed check, and any PHP warning, notice or deprecation.
set -u
[ $# -gt 0 ] || set -- php
here=$(cd "$(dirname "$0")" && pwd)
src=$(cd "$here/../../connector/wpbruecke-connector" && pwd)
bad=0
n=0
for f in $(find "$src" "$here" -name '*.php' | sort); do
  out=$("$@" -n -l "$f" 2>&1) || { echo "$out"; bad=1; }
  n=$((n + 1))
done
echo "PHP $("$@" -n -r 'echo PHP_VERSION;'): $n files linted"
for t in "$here"/test-*.php; do
  out=$("$@" -n -d display_errors=1 -d error_reporting=-1 "$t" "$src" 2>&1)
  code=$?
  if [ $code -ne 0 ] || echo "$out" | grep -Eq '^(FAIL|(PHP )?(Warning|Notice|Deprecated|Fatal error|Parse error):)'; then
    echo "--- $(basename "$t") failed (exit $code)"
    echo "$out" | grep -v '^ok '
    bad=1
  else
    echo "ok   $(basename "$t"): $(echo "$out" | grep -c '^ok ') checks"
  fi
done
exit $bad
