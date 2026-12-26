#!/bin/bash
# One command for every browser check of the direct-read component. See README.
# usage: run.sh [worktree] [t1 t2 ...]    env: PY, CHROME, KEEP=1 (keep run/)
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
export WT=$(cd "${1:-$HERE/../../wt-direct}" && pwd); shift || true
TESTS=${*:-t1 t2 t3 t4 t5}
export PY=${PY:-$HERE/../pv/bin/python} CHROME=${CHROME:-/opt/pw-browsers/chromium_headless_shell}
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy
export NO_PROXY='*' PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$HERE
export RUN=$(mktemp -d "$HERE/run.XXXXXX")
PIDS=()
finish() { kill "${PIDS[@]}" 2>/dev/null; wait 2>/dev/null; if [ "${KEEP:-}" ]; then rm -f "$RUN/M" "$RUN/k.pem"; echo "kept: $RUN"; else rm -rf "$RUN"; fi; }
trap finish EXIT
echo "head $(git -C "$WT" rev-parse HEAD), uncommitted files: $(git -C "$WT" status --porcelain | wc -l)"
head -c 32 /dev/urandom > "$RUN/M"   # a new bundle key; nothing real is used
(cd "$RUN" && openssl req -x509 -newkey rsa:2048 -nodes -keyout k.pem -out c.pem -days 2 -subj /CN=api.github.com \
  -addext "subjectAltName=DNS:api.github.com" 2>/dev/null)
free() { "$PY" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }
mkdir "$RUN/x"; (cd "$RUN/x" && GH=1 "$PY" -c 'import lib; lib.members()') || exit 2
JOBS=()
for t in $TESTS; do
  mkdir "$RUN/$t"; gh=$(free); port=$(free)
  "$PY" "$HERE/gh.py" "$gh" "$RUN" 2>"$RUN/$t/gh.log" & PIDS+=($!)
  sleep 1
  (cd "$RUN/$t" && GH=$gh PORT=$port "$PY" "$HERE/$t.py" >"$HERE/$t.out" 2>&1; echo "exit $?" >>"$HERE/$t.out") & JOBS+=($!)
done
wait "${JOBS[@]}"
bad=0
for t in $TESTS; do
  p=$(grep -c '^PASS' "$HERE/$t.out"); f=$(grep -c '^FAIL' "$HERE/$t.out"); x=$(tail -1 "$HERE/$t.out")
  echo "$t: $p PASS, $f FAIL, $x"; grep '^FAIL\|^INFO' "$HERE/$t.out"
  [ "$f" = 0 ] && [ "$x" = "exit 0" ] && [ "$p" -gt 0 ] || bad=1
done
[ $bad = 0 ] && echo "ALL PASS" || echo "NOT ALL PASS (see $HERE/t*.out)"
exit $bad
