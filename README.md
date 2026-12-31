# devbox-gc

Read-only disk usage and cleanup planning for AI agents, CI workers and developer boxes.
Linux, Python 3.10+, standard library only. No daemon, telemetry or delete command.

## Try it in a disposable workspace

```sh
base=$(mktemp -d)
mkdir -p "$base/jobs/build-42" "$base/jobs/cache"
printf demo > "$base/jobs/build-42/output"
printf '%s' '{"build-42":{"task":"build","state":"completed","exclusive":true,"kind":"scratch"},"cache":{"kind":"cache"}}' > "$base/rules.json"
python3 devbox_gc.py "$base/jobs" --manifest "$base/rules.json"
```

Expect `review` for build-42 and `keep` for cache. Without a manifest or event log every entry is kept.
Use a trusted scheduler to supply current metadata keyed by exact immediate child name.
Only completed, exclusively owned scratch with a nonblank task ID can qualify for review.
A nested .git, link, special file, device change or incomplete traversal vetoes review.

JSON includes filesystem free and total bytes and entries ranked by allocated bytes
(including directories, counting each inode once per entry). Estimates are not guaranteed
reclaimable: shared files can appear in multiple entries, and skipped trees are incomplete.
Run unprivileged on a dedicated, stable local scratch root without bind mounts. Same-device
bind mounts are not detected. Names may be sensitive; keep output local. A manifest is not
proof of ownership: check active jobs, open files and unsaved work manually before acting.
Never pipe this report into a delete command.

## Task lifecycle (read-only)

Instead of a manifest, a trusted scheduler can append one JSON object per line
outside the scanned root. Use a fresh task ID and fresh scratch names for each
run. Register all claims before use; append completion only after all writers
have stopped. Serialize writes and scan a stable, complete snapshot.

```jsonl
{"event":"start","task":"run-42","scratch":["build-42"],"cache":["cache"]}
{"event":"complete","task":"run-42"}
```

```sh
python3 devbox_gc.py "$base/jobs" --events "$base/events.jsonl"
```

`scratch` declares exclusive ownership; `cache` declares reusable resources.
Both lists are optional and contain direct child names only. A cache claim or
multiple claims always veto review. Missing completion (including crashes) and
unclaimed entries stay protected. Completed scratch still passes through all
filesystem checks. Malformed or out-of-order events invalidate the entire
report. Do not truncate history while resources remain or reuse names without
registering them: the log cannot identify a replacement at the same path.
This reads events only; it installs no hooks and never deletes resources.

## Scheduler hooks (Linux)

Use one persistent log per root in a trusted, stable directory outside the scan root.
Use a unique ID per run. Check the start exit code before launching work; record
completion only once all workers have stopped.

```sh
python3 devbox_hook.py ROOT --events LOG start t1 --scratch job --cache cache
python3 devbox_gc.py ROOT --events LOG
python3 devbox_hook.py ROOT --events LOG complete t1
python3 devbox_gc.py ROOT --events LOG
```

Repeat flags for multiple direct children. Writers lock and validate the full log
before appending; readers share the lock. Do not rotate or edit a live log. A
missing completion keeps scratch protected; investigate interrupted jobs before
recording completion manually. Caches stay protected. Review never deletes files.

## Development

Run `python3 -m unittest -v`. Planned: leases, cache budgets,
Git and container inventory, then separately approved cleanup with an audit trail.

## License

[MIT License](LICENSE) © 2026 Joey Wang.
## Optional task leases

```sh
python3 devbox_hook.py "$ROOT" --events "$LOG" start job --scratch job --lease-seconds 60
python3 devbox_hook.py "$ROOT" --events "$LOG" heartbeat job
```

Send a heartbeat every 20 seconds for this example. At 60 seconds without
renewal, scratch is marked `lease-expired` but stays `keep`: missed heartbeats
do not prove termination. A late heartbeat renews the lease. Only explicit
completion can qualify scratch for review. Caches remain protected.
