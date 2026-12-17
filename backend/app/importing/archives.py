"""Read bounded archive members through the OS libarchive; never extract paths."""
import ctypes as c
import ctypes.util
from dataclasses import dataclass
import os
from pathlib import PurePosixPath
import stat

from .fetch import FetchError


@dataclass
class Member:
    name: str
    content: bytes | None
    gap: str | None = None


def library():
    path = str(__import__('pathlib').Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/archiveint.dll') if os.name == 'nt' else ctypes.util.find_library('archive')
    if not path:
        raise FetchError('archive_unsupported', '系统缺少只读RAR解析库；未读取归档成员')
    try:
        lib = c.CDLL(path)
    except OSError:
        raise FetchError('archive_unsupported', '系统缺少只读RAR解析库；未读取归档成员') from None
    declarations = {
        'archive_read_new': (c.c_void_p, []),
        'archive_read_support_filter_all': (c.c_int, [c.c_void_p]),
        'archive_read_support_format_all': (c.c_int, [c.c_void_p]),
        'archive_read_open_memory': (c.c_int, [c.c_void_p, c.c_void_p, c.c_size_t]),
        'archive_read_next_header': (c.c_int, [c.c_void_p, c.POINTER(c.c_void_p)]),
        'archive_entry_pathname_utf8': (c.c_char_p, [c.c_void_p]),
        'archive_entry_size': (c.c_longlong, [c.c_void_p]),
        'archive_entry_filetype': (c.c_uint, [c.c_void_p]),
        'archive_entry_symlink': (c.c_char_p, [c.c_void_p]),
        'archive_entry_hardlink': (c.c_char_p, [c.c_void_p]),
        'archive_entry_is_encrypted': (c.c_int, [c.c_void_p]),
        'archive_read_data': (c.c_ssize_t, [c.c_void_p, c.c_void_p, c.c_size_t]),
        'archive_read_data_skip': (c.c_int, [c.c_void_p]),
        'archive_read_free': (c.c_int, [c.c_void_p]),
    }
    for name, (restype, argtypes) in declarations.items():
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = restype, argtypes
    return lib


def native_members(content, check=lambda: None):
    lib = library()
    handle = lib.archive_read_new()
    if not handle:
        raise FetchError('archive_failed', '归档解析器无法启动')
    raw = c.create_string_buffer(content)
    total = 0
    try:
        lib.archive_read_support_filter_all(handle)
        lib.archive_read_support_format_all(handle)
        if lib.archive_read_open_memory(handle, raw, len(content)) != 0:
            raise FetchError('archive_failed', '归档无法打开')
        entry = c.c_void_p()
        count = 0
        while True:
            check()
            status = lib.archive_read_next_header(handle, c.byref(entry))
            if status == 1:
                break
            if status < 0:
                raise FetchError('archive_failed', '归档成员目录读取失败')
            count += 1
            if count > 32:
                raise FetchError('archive_limit', '归档成员超过32项限制')
            name_raw = lib.archive_entry_pathname_utf8(entry)
            name = name_raw.decode('utf-8', errors='replace') if name_raw else '[unreadable-name]'
            mode = lib.archive_entry_filetype(entry)
            if stat.S_ISDIR(mode):
                continue
            path = PurePosixPath(name.replace('\\', '/'))
            size = lib.archive_entry_size(entry)
            total += max(0, size)
            unsafe = (not name_raw or path.is_absolute() or '..' in path.parts or ':' in name
                      or not stat.S_ISREG(mode) or lib.archive_entry_symlink(entry)
                      or lib.archive_entry_hardlink(entry) or lib.archive_entry_is_encrypted(entry))
            if unsafe or size < 0 or size > 12*1024*1024 or total > 24*1024*1024 or total > max(1, len(content))*100:
                yield Member(name, None, '拒绝不安全路径、链接、加密或体积超限的归档成员')
                lib.archive_read_data_skip(handle)
                continue
            chunks = []
            actual = 0
            buffer = c.create_string_buffer(65536)
            while True:
                check()
                read = lib.archive_read_data(handle, buffer, len(buffer))
                if read < 0:
                    raise FetchError('archive_failed', '归档成员内容读取失败')
                if read == 0:
                    break
                actual += read
                if actual > size or actual > 12*1024*1024:
                    raise FetchError('archive_limit', '归档成员实际解压体积超限')
                chunks.append(buffer.raw[:read])
            yield Member(name, b''.join(chunks))
    finally:
        lib.archive_read_free(handle)
