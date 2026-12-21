"""Explicit nonroot fixture uid/gid simulation; kernel IDs are unchanged.

Modes, inode/device identity, links, flock, descriptors and process IDs remain
real. No ownership or permission check is replaced with an unconditional pass.
"""
import os


def install():
    real_uid, real_gid = os.getuid(), os.getgid()
    if (real_uid, real_gid) != (1000, 1000):
        raise RuntimeError('unexpected-local-real-identity')
    original = {n: getattr(os, n) for n in ('stat', 'lstat', 'fstat', 'chown')}
    owners = {}

    def pathname(path, dir_fd=None):
        if isinstance(path, int): return os.readlink('/proc/self/fd/' + str(path))
        path = os.fsdecode(path)
        if dir_fd is not None and not os.path.isabs(path):
            path = os.path.join(os.readlink('/proc/self/fd/' + str(dir_fd)), path)
        return os.path.abspath(path)

    def fixture(path):
        return path.startswith('/run/pureline-admission-control-')

    def mapped(info, path):
        if path not in ('/', '/run') and not fixture(path): return info
        if path in ('/', '/run') and (info.st_uid, info.st_gid) == (0, 0): return info
        if (info.st_uid, info.st_gid) != (real_uid, real_gid):
            raise RuntimeError('fixture-not-owned-by-real-local-user')
        values = list(info)
        values[4], values[5] = owners.get((info.st_dev, info.st_ino), (0, 0))
        return os.stat_result(values)

    def stat(path, *args, **kwargs):
        return mapped(original['stat'](path, *args, **kwargs), pathname(path, kwargs.get('dir_fd')))

    def lstat(path, *args, **kwargs):
        return mapped(original['lstat'](path, *args, **kwargs), pathname(path, kwargs.get('dir_fd')))

    def fstat(fd):
        info, target = original['fstat'](fd), pathname(fd)
        return mapped(info, target) if fixture(target) or target in ('/', '/run') else info

    def chown(path, uid, gid, *, dir_fd=None, follow_symlinks=True):
        target = pathname(path, dir_fd)
        if not fixture(target): raise PermissionError('ownership-simulation-outside-fixture-refused')
        info = original['stat'](path, dir_fd=dir_fd, follow_symlinks=follow_symlinks)
        if info.st_uid != real_uid: raise PermissionError('fixture-owner-mismatch')
        previous = owners.get((info.st_dev, info.st_ino), (0, 0))
        owners[(info.st_dev, info.st_ino)] = (previous[0] if uid == -1 else uid,
                                           previous[1] if gid == -1 else gid)

    os.stat, os.lstat, os.fstat, os.chown = stat, lstat, fstat, chown
    # Only the subject's Python-level synthetic actor identity changes.
    # Kernel /proc credentials and os.getuid remain1000; no privilege is gained.
    os.geteuid = lambda: 0
    return {'real_uid': real_uid, 'real_gid': real_gid, 'python_geteuid_simulated': 0,
            'simulated_fields': ['fixture uid', 'fixture gid'], 'actual_chown_calls': 0}
