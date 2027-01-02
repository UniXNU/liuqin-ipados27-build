#!/usr/bin/env python3
"""Build a raw APFS tvOS root image from an extracted OTA file tree on macOS.

Pipeline:
  DEST/ --(hdiutil create -fs APFSX -srcfolder)--> UDRW image
        --(hdiutil attach -nomount + /dev/rdisk read)--> raw whole-disk image
The resulting raw image is what make-root-policies.py signs and what the
UniXNU userdata layout carries as the OS root window.

The source tree is extracted from Apple's OTA payload by iDroid fwprep; this
script never downloads or modifies proprietary inputs beyond reading DEST and
(optionally) deleting it when --discard-tree is given.
"""
import argparse
import hashlib
import json
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path


def log(message):
    print(f'[tvos-root-image {time.strftime("%H:%M:%S")}] {message}', flush=True)


def run(cmd, capture=False, check=True, env=None):
    log('+ ' + shlex.join([str(x) for x in cmd]))
    return subprocess.run(
        [str(x) for x in cmd], capture_output=capture, text=True, check=check, env=env
    )


def sha256_file(path, chunk=8 << 20):
    digest = hashlib.sha256()
    done = 0
    started = time.monotonic()
    with open(path, 'rb') as handle:
        while True:
            block = handle.read(chunk)
            if not block:
                break
            digest.update(block)
            done += len(block)
            if done % (1 << 30) < chunk:
                log(f'  hashed {done >> 20} MiB ({done / max(time.monotonic() - started, 0.001) / (1 << 20):.0f} MiB/s)')
    return digest.hexdigest()


def tree_stats(root):
    files = 0
    logical = 0
    hardlink_unique = set()
    for base, dirs, names in os.walk(root):
        for name in names:
            path = os.path.join(base, name)
            try:
                st = os.lstat(path)
            except FileNotFoundError:
                continue
            files += 1
            if not os.path.islink(path):
                key = (st.st_dev, st.st_ino)
                if key not in hardlink_unique:
                    hardlink_unique.add(key)
                    logical += st.st_size
    return files, logical


def attach_devices(image, mount):
    args = ['hdiutil', 'attach']
    if not mount:
        args.append('-nomount')
    args += ['-readonly', '-noverify', '-noautofsck', '-nobrowse', '-plist', str(image)]
    result = run(args, capture=True)
    try:
        data = plistlib.loads(result.stdout.encode())
    except Exception as error:
        raise SystemExit(f'cannot parse hdiutil attach plist: {error}\n{result.stdout[-2000:]}') from error
    entities = data.get('system-entities', [])
    whole = ''
    mountpoints = []
    for entity in entities:
        if entity.get('whole-disk') and entity.get('dev-entry'):
            whole = entity['dev-entry']
        mountpoint = entity.get('mount-point')
        if mountpoint:
            mountpoints.append(mountpoint)
    if not whole:
        match = re.search(r'(/dev/disk\d+)', result.stdout)
        if match:
            whole = match.group(1)
    if not whole:
        raise SystemExit(f'hdiutil attach returned no device:\n{result.stdout[-2000:]}')
    return whole, mountpoints


def detach(dev):
    for _ in range(3):
        result = run(['hdiutil', 'detach', dev], capture=True, check=False)
        if result.returncode == 0:
            return
        time.sleep(2)
    run(['hdiutil', 'detach', '-force', dev], check=False)


def mount_volume_uuid(dmg):
    dev = None
    try:
        dev, mountpoints = attach_devices(dmg, mount=True)
        log(f'attached {dmg} as {dev}; mount points: {mountpoints}')
        candidates = []
        for mountpoint in mountpoints:
            try:
                info = plistlib.loads(run(['diskutil', 'info', '-plist', mountpoint], capture=True).stdout.encode())
            except Exception as error:
                log(f'diskutil info {mountpoint} failed: {error}')
                continue
            uuid = info.get('VolumeUUID')
            fs = info.get('FilesystemType') or info.get('FilesystemName') or ''
            log(f'  volume {mountpoint}: fs={fs!r} uuid={uuid!r}')
            if uuid:
                candidates.append((mountpoint, uuid, fs))
        if not candidates:
            # Fall back to querying every non-whole-disk entity.
            for entity in []:
                pass
        if not candidates:
            raise SystemExit('no mounted volume with a VolumeUUID was found in the image')
        mountpoint, uuid, fs = candidates[0]
        return uuid.upper(), fs, mountpoint
    finally:
        if dev:
            detach(dev)


def extract_raw(dmg, raw, total):
    dev = None
    try:
        dev, _ = attach_devices(dmg, mount=False)
        rawdev = dev.replace('/dev/disk', '/dev/rdisk')
        partial = raw.with_name(raw.name + '.partial')
        if partial.exists():
            partial.unlink()
        done = 0
        started = time.monotonic()
        log(f'reading {total} bytes from {rawdev} -> {raw}')
        with open(partial, 'wb') as target, open(rawdev, 'rb', buffering=0) as handle:
            while done < total:
                block = handle.read(min(8 << 20, total - done))
                if not block:
                    raise SystemExit(f'short read at {done}/{total} bytes from {rawdev}')
                target.write(block)
                done += len(block)
                if done % (1 << 30) < (8 << 20):
                    elapsed = max(time.monotonic() - started, 0.001)
                    log(f'  copied {done >> 20} MiB ({done / elapsed / (1 << 20):.0f} MiB/s)')
        partial.replace(raw)
        return done
    finally:
        if dev:
            detach(dev)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--tree', type=Path, required=True, help='extracted OTA System volume file tree (DEST)')
    parser.add_argument('--output', type=Path, required=True, help='final raw whole-disk image path')
    parser.add_argument('--report', type=Path, help='JSON report path (default: OUTPUT.json)')
    parser.add_argument('--work-image', type=Path, help='temporary UDRW image (default: OUTPUT.work.dmg)')
    parser.add_argument('--size-gib', type=int, default=24, help='APFS volume/container size in GiB')
    parser.add_argument('--volume-name', default='OS')
    parser.add_argument('--filesystem', default='APFSX', choices=('APFS', 'APFSX'))
    parser.add_argument('--discard-tree', action='store_true', help='delete DEST after the APFS image is created')
    parser.add_argument('--discard-work-image', action='store_true', help='delete the UDRW image after raw extraction')
    args = parser.parse_args()

    tree = args.tree.resolve()
    output = args.output.resolve()
    report_path = (args.report or Path(str(output) + '.json')).resolve()
    work_image = (args.work_image or Path(str(output) + '.work.dmg')).resolve()
    if not tree.is_dir():
        raise SystemExit(f'source tree not found: {tree}')
    if not (tree / 'System').exists() and not (tree / 'sbin').exists():
        log('WARNING: DEST has neither System/ nor sbin/; is this really the OTA System volume root?')
    files, logical = tree_stats(tree)
    if files < 1000:
        raise SystemExit(f'source tree has only {files} files; extraction looks incomplete')
    log(f'source tree: {files} entries, {logical / (1 << 30):.2f} GiB logical')
    if logical > args.size_gib * (1 << 30) * 0.9:
        raise SystemExit(f'source tree is {logical / (1 << 30):.2f} GiB; raise --size-gib above {args.size_gib}')

    sudo = subprocess.run(['sudo', '-n', 'true'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    if sudo:
        log('sudo -n is available: preserving root:wheel ownership of the tvOS root volume')
        run(['sudo', '-n', 'chown', '-R', 'root:wheel', tree])
    else:
        log('WARNING: sudo -n is unavailable; the image will keep the runner user ownership')

    output.parent.mkdir(parents=True, exist_ok=True)
    work_image.parent.mkdir(parents=True, exist_ok=True)
    if work_image.exists():
        work_image.unlink()
    base_cmd = []
    if sudo:
        base_cmd += ['sudo', '-n']
    base_cmd += ['hdiutil', 'create', '-fs', args.filesystem, '-volname', args.volume_name,
                 '-srcfolder', str(tree), '-format', 'UDRW', '-ov', str(work_image)]
    filesystems = [args.filesystem]
    if args.filesystem == 'APFSX':
        filesystems.append('APFS')
    candidates = []
    for filesystem in filesystems:
        # hdiutil -srcfolder normally estimates its own size; try the explicit
        # size first, then the documented srcfolder-only form.
        sized = [str(x) for x in base_cmd]
        sized[sized.index('-fs') + 1] = filesystem
        candidates.append(sized[:4] + ['-size', f'{args.size_gib}g'] + sized[4:])
        candidates.append(sized)
    created = False
    errors = []
    for cmd in candidates:
        run_show = ' '.join(shlex.quote(str(x)) for x in cmd)
        log('+ ' + run_show)
        result = subprocess.run([str(x) for x in cmd], capture_output=True, text=True)
        if result.stdout.strip():
            print(result.stdout.strip(), flush=True)
        if result.stderr.strip():
            print(result.stderr.strip(), flush=True)
        if result.returncode == 0:
            created = True
            break
        errors.append(f'{run_show}: exit {result.returncode}: {result.stderr.strip()[-400:]}')
        if work_image.exists():
            try:
                work_image.unlink()
            except OSError:
                pass
    if not created:
        raise SystemExit('all hdiutil create variants failed:\n' + '\n'.join(errors))
    if sudo:
        run(['sudo', '-n', 'chown', str(os.getuid()) + ':' + str(os.getgid()), str(work_image)])

    if args.discard_tree:
        log('discarding extracted tree to reclaim runner disk')
        if sudo:
            run(['sudo', '-n', 'rm', '-rf', '--', str(tree)])
        else:
            shutil.rmtree(tree, ignore_errors=True)

    meta = plistlib.loads(run(['hdiutil', 'imageinfo', '-plist', str(work_image)], capture=True).stdout.encode())
    size_info = meta.get('Size Information', {})
    total = int(size_info.get('Total Bytes', 0))
    if total <= 0:
        raise SystemExit(f'cannot read image total bytes from hdiutil imageinfo: {size_info}')
    log(f'UDRW image: {work_image.stat().st_size} bytes on disk, {total} bytes raw disk')

    uuid, fs, mountpoint = mount_volume_uuid(work_image)
    log(f'mounted volume: uuid={uuid} fs={fs} mount={mountpoint}')

    raw_partial = output.with_name(output.name + '.partial')
    if raw_partial.exists():
        raw_partial.unlink()
    extract_raw(work_image, raw_partial, total)
    raw_partial.replace(output)
    if args.discard_work_image:
        work_image.unlink(missing_ok=True)

    digest = sha256_file(output)
    report = {
        'schema': 'unixnu-tvos-root-image-v1',
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'source_tree': str(tree),
        'discarded_source_tree': bool(args.discard_tree),
        'files': files,
        'logical_bytes': logical,
        'image': str(output),
        'image_bytes': total,
        'image_sha256': digest,
        'volume_uuid': uuid,
        'filesystem': fs,
        'volume_name': args.volume_name,
        'filesystem_type': args.filesystem,
        'size_gib': args.size_gib,
        'host_only': True,
        'hardware_tested': False,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    log(f'raw root image ready: {output} ({total} bytes, sha256 {digest}, uuid {uuid})')
    log(f'report: {report_path}')


if __name__ == '__main__':
    main()
