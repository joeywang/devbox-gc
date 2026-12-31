"""Read-only space planner for dedicated job directories on Linux."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import stat
import time


def inspect_entry(parent, name, device, seen, flags):
    if name == '.git':
        flags.add('git')
    try:
        info = os.stat(name, dir_fd=parent, follow_symlinks=False)
        key = (info.st_dev, info.st_ino)
        if info.st_dev != device:
            flags.add('other-device')
            return 0
        if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
            flags.add('shared')
        if key in seen:
            flags.add('duplicate')
            return 0
        seen.add(key)
        size = info.st_blocks * 512
        if stat.S_ISDIR(info.st_mode):
            fd = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            try:
                opened = os.fstat(fd)
                if (opened.st_dev, opened.st_ino) != key:
                    flags.add('changed')
                    return 0
                for child in os.listdir(fd):
                    size += inspect_entry(fd, child, device, seen, flags)
            finally:
                os.close(fd)
        elif not stat.S_ISREG(info.st_mode):
            flags.add('link-or-special')
        return size
    except (OSError, RecursionError):
        flags.add('incomplete')
        return 0


def plan(root, manifest):
    if not isinstance(manifest, dict):
        raise ValueError('manifest must be a JSON object')
    items = []
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        device = os.fstat(fd).st_dev
        for name in os.listdir(fd):
            rule = manifest.get(name)
            flags = set()
            if not (isinstance(rule, dict) and rule.get('state') == 'completed'
                    and rule.get('kind') == 'scratch' and rule.get('exclusive') is True
                    and isinstance(rule.get('task'), str) and rule['task'].strip()):
                flags.add('not-exclusive-completed-scratch')
            if isinstance(rule, dict) and rule.get('state') == 'expired':
                flags.add('lease-expired')
            size = inspect_entry(fd, name, device, set(), flags)
            items.append(dict(name=name, bytes=size, action='keep' if flags else 'review',
                              reasons=sorted(flags)))
        usage = shutil.disk_usage(fd)
    finally:
        os.close(fd)
    return dict(free_bytes=usage.free, total_bytes=usage.total,
                items=sorted(items, key=lambda item: (-item['bytes'], item['name'])))


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError('duplicate field')
    return fields


def event_rules(path):
    with path.open(encoding='utf8') as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        return parse_events(stream)


def parse_events(stream, now=None):
    leases = {}
    if now is None:
        now = int(time.time())
    started, completed = set(), set()
    owners = {}
    for number, line in enumerate(stream, 1):
        try:
            row = json.loads(line, object_pairs_hook=unique_fields)
            if not isinstance(row, dict):
                raise ValueError('expected object')
            task = row.get('task')
            if not isinstance(task, str) or not task.strip():
                raise ValueError('invalid task')
            if row.get('event') == 'heartbeat':
                at = row.get('at')
                if (set(row) != {'event', 'task', 'at'} or task not in leases or
                        task in completed or type(at) is not int or at < leases[task][0]):
                    raise ValueError('invalid heartbeat')
                leases[task] = (at, leases[task][1])
                continue
            if row.get('event') == 'complete':
                if set(row) != {'event', 'task'} or task not in started or task in completed:
                    raise ValueError('unexpected completion')
                completed.add(task)
                continue
            if (row.get('event') != 'start' or task in started or
                    set(row) - {'event', 'task', 'scratch', 'cache', 'at', 'lease_seconds'}):
                raise ValueError('unexpected start or unknown field')
            if 'at' in row or 'lease_seconds' in row:
                at, ttl = row.get('at'), row.get('lease_seconds')
                if type(at) is not int or at < 0 or type(ttl) is not int or ttl <= 0:
                    raise ValueError('invalid lease')
                leases[task] = (at, ttl)
            started.add(task)
            for kind in ('scratch', 'cache'):
                names = row.get(kind, [])
                if not isinstance(names, list):
                    raise ValueError('expected list')
                for name in names:
                    if (not isinstance(name, str) or not name.strip() or
                            name in ('.', '..') or '/' in name or '\x00' in name):
                        raise ValueError('expected direct child name')
                    # A cache or repeated claim permanently vetoes review in this log.
                    owners[name] = task if kind == 'scratch' and name not in owners else None
        except ValueError as error:
            raise ValueError(f'event line {number}: {error}') from error
    rules = {name: dict(task=task, state='completed', exclusive=True, kind='scratch')
             for name, task in owners.items() if task in completed}
    for name, task in owners.items():
        if task in leases and task not in completed:
            last, ttl = leases[task]
            if now >= last + ttl:
                rules[name] = {'state': 'expired'}
    return rules


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--manifest', type=Path)
    source.add_argument('--events', type=Path, help='trusted task lifecycle JSONL log')
    args = parser.parse_args()
    try:
        if args.events:
            rules = event_rules(args.events)
        else:
            rules = json.loads(args.manifest.read_text(encoding='utf8')) if args.manifest else {}
        print(json.dumps(plan(args.root, rules), indent=2))
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()