# FSX492

Group Members
- member1 (email1)
- member2 (email2)
- member3 (email3)

Additional features implemented:

- [ ] symlinks (2% extra credit)

# Implemented Functions

## `blkdev.c`

These functions simulate disk operations.
They are critical for anything to work correctly.

- [x] `blkdev_read`
- [x] `blkdev_write`
- [x] `blkdev_flush`
- [x] `blkdev_close`

## `fsx492.c`

### Helpers

These are important helper functions.

- [x] `search_block` (optional if not needed)
- [x] `find_entry`
- [x] `_link`
- [x] `_unlink`

### FUSE Callbacks

These are the FUSE callbacks that need to be implemented.
(All FUSE callbacks that currently return `-ENOSYS`)

They are listed in suggested order of implementation.

- [x] `fsx492_getattr` (high priority)
- [x] `fsx492_opendir` (high priority)
- [x] `fsx492_releasedir` (high priority)
- [x] `fsx492_mkdir`
- [x] `fsx492_rmdir`
- [x] `fsx492_open`
- [x] `fsx492_release`
- [x] `fsx492_write` (difficult)
- [x] `fsx492_link`
- [x] `fsx492_chmod`

The following callbacks are already implemented for you:
`fsx492_init`, `fsx492_destroy`, `fsx492_read`, `fsx492_readdir`,
`fsx492_mknod`, `fsx492_unlink`, `fsx492_truncate`, `fsx492_rename`,
`fsx492_utimens`, and `fsx492_statfs`.

For symlinks (extra credit):
(Note that these functions do not exist in the template, you must add them
and register them in `fsx492_ops`. The kernel resolves symlinks for you.)

- [ ] `fsx492_symlink`
- [ ] `fsx492_readlink`



## `test.py`

You must write tests that exercise all FUSE callbacks.
See the `test.py` file for examples of how these can be written.

You should create tests for at least the following conditions:

- [x] adding and removing files from subdirectories
- [x] adding then removing more than a block's worth of directories (at once)
- [x] overwriting a file (see `open` behavior)
- [x] opening a file in "append" mode (see `open` behavior)
- [x] counting hard links
- [x] update access/modification time
- [x] changing permissions

If you implement symlinks:

- [ ] resolve symlink to file and directory
- [ ] read and write to file via symlink
- [ ] link/unlink directory entries via symlink
- [ ] resolve symlinks to symlinks


# Helpful Links

- [Geoff Kuenning's (Harvey Mudd) FUSE Documentation](https://www.cs.hmc.edu/~geoff/classes/hmc.cs135.201109/homework/fuse/fuse_doc.html)
- [libfuse source](https://github.com/libfuse/libfuse)
- [libfuse documentation](https://libfuse.github.io/doxygen/index.html)
  - [libfuse operations documentation](https://libfuse.github.io/doxygen/structfuse__operations.html)
- [Open Group Base Specifications Issue 8](https://pubs.opengroup.org/onlinepubs/9799919799/)
  - [Open Group Base Spec Headers](https://pubs.opengroup.org/onlinepubs/9799919799/idx/head.html)
- [linux man-pages](https://man7.org/linux/man-pages/)
  - [select(2)](https://man7.org/linux/man-pages/man2/select.2.html) (for `fd_set`)
- [C standard reference](https://en.cppreference.com/c)


# ImHex Helper Script

If you would like to use [ImHex](https://docs.werwolv.net/imhex), here is a basic script that highlights the superblock, the inodes, and the first block of entries in the root directory.

```imhex
struct superblock {
    u32 magic;
    u32 inode_map_sz;
    u32 block_map_sz;
    u32 inode_region_sz;
    u32 total_blocks;
    u32 root_inode;
    char __padding[1024 - 6 * 4];
};

struct inode {
    u32 ino;
    u32 mode;
    u16 uid;
    u16 gid;
    u32 size;
    u16 nlink;
    u16 blocks;
    u32 atime;
    u32 ctime;
    u32 mtime;
    u32 direct[6];
    u32 indir1;
    u32 indir2;
};

struct dirent {
    u32 inode;
    char name[28];
};

superblock sb @ 0x0;
inode inodes[64] @ 0x800;
dirent root[32] @ 0x1c00;
```

