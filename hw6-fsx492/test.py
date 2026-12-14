#!/usr/bin/env python3
import os
import subprocess
import threading
import time
import tempfile
import shutil
import signal
import stat                     # S_IMODE / S_ISREG / S_ISDIR for the tests
import sys
import traceback

# -------- CONFIG --------
FUSE_BINARY = "fsx492"          # your compiled FS
# run single threaded debug mode; disable attribute/entry caching to match
# the autograder (so stale cached attributes cannot hide bugs)
FUSE_ARGS = ["-f", "-d", "-s", "-o", "attr_timeout=0,entry_timeout=0"]
MOUNT_TIMEOUT = 10              # seconds
# ------------------------


##############################################################################
# BEGIN TEST DEFINITIONS
##############################################################################

# define tests below by creating functions that are prefixed with "test_"


def test_basic(mountpoint):

    # TEST: directory listing

    print(f"[test] list {mountpoint}")
    entries = os.listdir(mountpoint)
    print(entries)
    assert "hello.txt" in entries, "readdir missing file"

    # TEST: file existence
    path = os.path.join(mountpoint, "hello.txt")
    print(f"[test] file existence: {path}")
    assert os.path.exists(path), "file missing"

    # TEST: read
    print(f"[test] read {path}")
    with open(path, "r") as f:
        data = f.read()
    assert "hello" in data, "unexpected file content"

    # TEST: partial read
    print(f"[test] partial read {path}")
    with open(path, "r") as f:
        f.seek(6)
        data = f.read()
    assert "world" in data, "partial read failed"

    # TEST: out of bounds read
    print(f"[test] out of bounds read {path}")
    with open(path, "r") as f:
        f.seek(30)
        data = f.read()
    assert len(data) == 0, "out of bounds read should return nothing"

    # TEST: stat
    print(f"[test] stat {path}")
    st = os.stat(path)
    assert st.st_size == len("hello world!\n"), "invalid file size"

    print("[test] passed basic")


def test_large_file(mountpoint):

    # TEST: large file copy
    src = "./data/gospels.txt"
    assert os.path.exists(src), "src not found: {}".format(src)

    dst = f"{mountpoint}/{os.path.basename(src)}"
    shutil.copy(src, dst)
    assert os.path.exists(dst), "copy failed: {} does not exist".format(dst)

    with open(src, 'rb') as f:
        srcdata = f.read()

    with open(dst, 'rb') as f:
        dstdata = f.read()

    assert len(srcdata) == len(dstdata), \
        "length check failed: {} (src) != {} (dst)".format(
            len(srcdata), len(dstdata))

    diff = -1
    for i in range(len(srcdata)):
        if srcdata[i] != dstdata[i]:
            diff = i
            break

    assert diff < 0, "data different @ {}:\nsrc: {}\ndst: {}".format(
        diff, srcdata[diff:diff+10], dstdata[diff:diff+10])

    print("[test] passed large file")


# ---------------------------------------------------------------------------
# REQUIRED TESTS. each test runs on a fresh copy of the image
# (/ holds hello.txt, dir1, dir2, dir3) and builds every path from the
# `mountpoint` argument, so it works wherever the file system is mounted.
# ---------------------------------------------------------------------------


def test_subdir_files(mountpoint):
    a = os.path.join(mountpoint, "a")
    ab = os.path.join(a, "b")
    os.mkdir(a)
    os.mkdir(ab)

    f = os.path.join(ab, "f.txt")
    with open(f, "w") as fh:
        fh.write("hi\n")
    assert "f.txt" in os.listdir(ab), "f.txt missing from a/b"

    with open(f, "r") as fh:
        assert fh.read() == "hi\n", "wrong content in a/b/f.txt"
    assert os.stat(f).st_size == 3, "wrong size for a/b/f.txt"

    os.remove(f)
    assert "f.txt" not in os.listdir(ab), "f.txt still listed after remove"
    assert not os.path.exists(f), "f.txt still exists after remove"

    os.rmdir(ab)
    os.rmdir(a)
    assert "a" not in os.listdir(mountpoint), "a still listed after rmdir"

    print("[test] passed subdir_files")


def test_many_dirs(mountpoint):
    # why 40: a directory block holds 32 entries, so 40 dirs + `.` + `..`
    # forces a 2nd directory block. limits: 64 inodes, 192 entries per dir.
    big = os.path.join(mountpoint, "big")
    os.mkdir(big)

    names = [f"d{i}" for i in range(40)]
    for name in names:
        os.mkdir(os.path.join(big, name))

    listing = os.listdir(big)
    assert len(listing) == 40, f"expected 40 dirs, got {len(listing)}"
    for name in names:
        assert name in listing, f"{name} missing from listing"
        p = os.path.join(big, name)
        assert stat.S_ISDIR(os.stat(p).st_mode), f"{name} is not a directory"

    for name in names:
        os.rmdir(os.path.join(big, name))
    assert os.listdir(big) == [], "big is not empty after rmdir of all dirs"

    os.rmdir(big)
    assert "big" not in os.listdir(mountpoint), "big still listed after rmdir"

    print("[test] passed many_dirs")


def test_overwrite(mountpoint):
    path = os.path.join(mountpoint, "f.txt")
    with open(path, "w") as fh:
        fh.write("x" * 3000)

    with open(path, "w") as fh:
        fh.write("new")

    assert os.stat(path).st_size == 3, "size wrong after overwrite"
    with open(path, "r") as fh:
        assert fh.read() == "new", "old content left after overwrite"

    print("[test] passed overwrite")


def test_append(mountpoint):
    path = os.path.join(mountpoint, "f.txt")
    with open(path, "w") as fh:
        fh.write("abc")

    with open(path, "a") as fh:
        fh.write("def")
    with open(path, "r") as fh:
        assert fh.read() == "abcdef", "append content wrong"
    assert os.stat(path).st_size == 6, "size wrong after append"

    with open(path, "a") as fh:
        fh.write("ghi")
    with open(path, "r") as fh:
        assert fh.read() == "abcdefghi", "second append content wrong"

    print("[test] passed append")


def test_hard_links(mountpoint):
    f = os.path.join(mountpoint, "f.txt")
    g = os.path.join(mountpoint, "g.txt")
    with open(f, "w") as fh:
        fh.write("one\n")
    assert os.stat(f).st_nlink == 1, "new file nlink should be 1"

    os.link(f, g)
    assert os.stat(f).st_nlink == 2, "f nlink should be 2 after link"
    assert os.stat(g).st_nlink == 2, "g nlink should be 2 after link"
    # st_ino is not compared: FUSE replaces it with its own node id (no
    # `use_ino`), so it differs per name. instead, show both names share
    # one inode: append via g, then read via f -> the new text shows up
    with open(g, "a") as fh:
        fh.write("two\n")
    with open(f, "r") as fh:
        assert fh.read() == "one\ntwo\n", "append via g not visible via f"

    os.remove(f)
    assert os.stat(g).st_nlink == 1, "nlink should drop to 1 after remove"
    with open(g, "r") as fh:
        assert fh.read() == "one\ntwo\n", "content lost after remove"

    n = os.stat(mountpoint).st_nlink
    d = os.path.join(mountpoint, "d")
    os.mkdir(d)
    assert os.stat(d).st_nlink == 2, "new dir nlink should be 2"
    assert os.stat(mountpoint).st_nlink == n + 1, "parent nlink not raised by .."

    os.rmdir(d)
    assert os.stat(mountpoint).st_nlink == n, "parent nlink not restored"

    print("[test] passed hard_links")


def test_times(mountpoint):
    f = os.path.join(mountpoint, "f.txt")
    with open(f, "w") as fh:
        fh.write("hello\n")

    os.utime(f, (1000, 2000))
    st = os.stat(f)
    assert int(st.st_atime) == 1000, "atime not set by utime"
    assert int(st.st_mtime) == 2000, "mtime not set by utime"

    with open(f, "r") as fh:
        fh.read()
    st = os.stat(f)
    assert st.st_atime > 1000, "read did not update atime"
    assert int(st.st_mtime) == 2000, "read changed mtime"

    os.utime(f, (1000, 2000))
    with open(f, "a") as fh:
        fh.write("more\n")
    st = os.stat(f)
    assert st.st_mtime > 2000, "write did not update mtime"
    assert st.st_atime > 1000, "write did not update atime"

    print("[test] passed times")


def test_chmod(mountpoint):
    f = os.path.join(mountpoint, "f.txt")
    with open(f, "w") as fh:
        fh.write("x")

    os.chmod(f, 0o600)
    st = os.stat(f)
    assert stat.S_IMODE(st.st_mode) == 0o600, "chmod 600 not applied"
    assert stat.S_ISREG(st.st_mode), "file type lost after chmod"

    os.chmod(f, 0o755)
    st = os.stat(f)
    assert stat.S_IMODE(st.st_mode) == 0o755, "chmod 755 not applied"
    assert stat.S_ISREG(st.st_mode), "file type lost after second chmod"

    d = os.path.join(mountpoint, "d")
    os.mkdir(d)
    os.chmod(d, 0o700)
    st = os.stat(d)
    assert stat.S_IMODE(st.st_mode) == 0o700, "chmod 700 on dir not applied"
    assert stat.S_ISDIR(st.st_mode), "dir type lost after chmod"

    print("[test] passed chmod")



##############################################################################
# END TEST DEFINITIONS
##############################################################################

TESTS = {
    k[len('test_'):]: v for k, v in globals().items() if k.startswith('test_')
}


def reset_mount(mountpoint, fs_name=FUSE_BINARY):
    """reset fuse filesystem mountpoint after failure"""
    result = subprocess.run(
        ['mount'],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False)

    if fs_name in result.stdout:
        subprocess.run(
            ['fusermount', '-u', mountpoint],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False)

    try:
        shutil.rmtree(mountpoint)
    except Exception:
        pass

    os.makedirs(mountpoint, exist_ok=True)

def is_mounted(mountpoint, fs_name=None):
    mountpoint = os.path.abspath(mountpoint)

    try:
        with open("/proc/self/mounts", "r") as f:
            lines = [line.strip() for line in f.readlines()]

        for line in lines:
            parts = line.split()
            if len(parts) < 3:
                continue

            dev, mnt, fstype = parts[:3]

            if os.path.abspath(mnt) == mountpoint:
                if fs_name is None:
                    return True
                if fs_name in dev or fs_name in fstype:
                    return True
        return False
    except Exception:
        return False


def wait_for_mount(mountpoint, timeout=MOUNT_TIMEOUT):
    """Wait until mountpoint is ready by probing it."""
    start = time.time()
    while time.time() - start < timeout:
        if is_mounted(mountpoint, fs_name="fsx492"):
            return True
        time.sleep(0.1)
    return False


def run_filesystem(mountpoint, imgpath, ready_event, stop_event,
        logfile="fsx492.log"):
    """Run the FUSE filesystem."""
    cmd = (['stdbuf', '-oL', '-eL'] + [f"./{FUSE_BINARY}"] + FUSE_ARGS
        + ["--img", imgpath, mountpoint])

    # unmount file system if needed first
    reset_mount(mountpoint)

    log = open(logfile, 'w')
    proc = subprocess.Popen(
        cmd,
        stdout=log,
        stderr=subprocess.STDOUT,
        text=True
    )

    # Wait until mount is ready
    if wait_for_mount(mountpoint):
        print("[fs] mounted")
        ready_event.set()
    else:
        print("[fs] mount timeout")
        proc.terminate()
        return

    # Keep process alive until stop_event
    while not stop_event.is_set():
        if proc.poll() is not None:
            print("[fs] process exited early!")
            return
        time.sleep(0.2)

    log.close()
    print("[fs] shutting down...")
    proc.send_signal(signal.SIGINT)

    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def run_tests(test, mountpoint, ready_event, stop_event):
    """Run filesystem tests."""
    ready_event.wait()

    print(f"[test] starting test: {test}")

    try:
        TESTS[test](mountpoint)
    except AssertionError as e:
        print(f"[test] FAILED: {e}")
    except Exception:
        # any other exception (e.g. OSError from a failed syscall) also fails
        traceback.print_exc()
        print(f"[test] FAILED: unexpected exception in {test}")
    finally:
        stop_event.set()


if __name__ == "__main__":
    DEFAULT_MOUNTPOINT = './testfs'
    DEFAULT_IMAGE = 'data/test.img'
    import argparse
    parser = argparse.ArgumentParser('test.py',
        description="test script for fsx492")
    parser.add_argument('test', type=str, default='basic',
        help=f"options: {','.join(TESTS.keys())}")
    parser.add_argument('--mountpoint', type=str, default=DEFAULT_MOUNTPOINT,
        help=f"the path to mount at (default {DEFAULT_MOUNTPOINT})")
    parser.add_argument('--img', type=str, default='data/test.img',
        help=("the path to the image file, which will be restored from backup "
            f"(default: {DEFAULT_IMAGE})"))

    args = parser.parse_args()

    mountpoint = args.mountpoint
    assert args.test in TESTS, "test not found: {}".format(args.test)
    assert callable(TESTS[args.test]), "not callable: {}".format(args.test)

    imgpath = args.img
    assert os.path.exists(imgpath), "file not found: {}".format(imgpath)
    imgbkp = f"{imgpath}.bkp"
    assert os.path.exists(imgbkp), "could not find backup: {}".format(imgbkp)

    print(f"[main] cwd: {os.getcwd()}")
    print(f"[main] mountpoint: {mountpoint}")
    print(f"[main] restoring {imgpath} from {imgbkp}")
    shutil.copy(imgbkp, imgpath)

    ready_event = threading.Event()
    stop_event = threading.Event()

    fs_thread = threading.Thread(
        target=run_filesystem,
        args=(mountpoint, imgpath, ready_event, stop_event),
        daemon=True
    )

    test_thread = threading.Thread(
        target=run_tests,
        args=(args.test, mountpoint, ready_event, stop_event),
        daemon=True
    )

    fs_thread.start()
    test_thread.start()

    test_thread.join()
    stop_event.set()
    fs_thread.join()

    # Try to unmount (Linux)
    print("[main] unmounting...")
    subprocess.run(["fusermount", "-u", mountpoint],
                   stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)

    shutil.rmtree(mountpoint)
    print("[main] done")


