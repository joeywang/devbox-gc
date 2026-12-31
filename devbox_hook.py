"""Record task transitions without modifying task resources."""
import argparse
import fcntl
import itertools
import json
import os
from pathlib import Path
import stat
import time

from devbox_gc import parse_events


def append_event(root, path, event):
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError('root must be a directory')
    path = path.parent.resolve(strict=True) / path.name
    if path.is_relative_to(root):
        raise ValueError('events must be outside the scan root')
    flags = os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CREAT
    with os.fdopen(os.open(path, flags, 0o600), 'a+', encoding='utf8', newline='') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('expected a regular, single-link event log')
        fcntl.flock(stream, fcntl.LOCK_EX)
        if os.fstat(stream.fileno()).st_size and os.pread(stream.fileno(), 1, os.fstat(stream.fileno()).st_size - 1) != b'\n':
            raise ValueError('incomplete event log')
        stream.seek(0)
        if 'lease_seconds' in event or event['event'] == 'heartbeat':
            event['at'] = int(time.time())
        line = json.dumps(event) + '\n'
        parse_events(itertools.chain(stream, [line]))
        stream.write(line)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--events', required=True, type=Path)
    commands = parser.add_subparsers(dest='event', required=True)
    start = commands.add_parser('start')
    start.add_argument('task')
    start.add_argument('--scratch', action='append', default=[])
    start.add_argument('--cache', action='append', default=[])
    start.add_argument('--lease-seconds', type=int, default=argparse.SUPPRESS)
    commands.add_parser('heartbeat').add_argument('task')
    commands.add_parser('complete').add_argument('task')
    args = vars(parser.parse_args())
    try:
        append_event(args.pop('root'), args.pop('events'), args)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
