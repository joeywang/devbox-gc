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

Expect `review` for build-42 and `keep` for cache. Without a manifest every entry is kept.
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

## Development

Run `python3 -m unittest -v`. Planned: task lifecycle hooks and leases, cache budgets,
Git and container inventory, then separately approved cleanup with an audit trail.

## License

License selection pending. Public preview only; no open-source license granted yet.
