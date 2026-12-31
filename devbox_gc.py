"""Read-only space planner for dedicated job directories on Linux."""
import argparse
import json
import os
from pathlib import Path
import shutil
import stat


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
            size = inspect_entry(fd, name, device, set(), flags)
            items.append(dict(name=name, bytes=size, action='keep' if flags else 'review',
                              reasons=sorted(flags)))
        usage = shutil.disk_usage(fd)
    finally:
        os.close(fd)
    return dict(free_bytes=usage.free, total_bytes=usage.total,
                items=sorted(items, key=lambda item: (-item['bytes'], item['name'])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--manifest', type=Path)
    args = parser.parse_args()
    try:
        rules = json.loads(args.manifest.read_text(encoding='utf8')) if args.manifest else {}
        print(json.dumps(plan(args.root, rules), indent=2))
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
