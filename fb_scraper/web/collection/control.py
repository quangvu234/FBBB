"""Đọc pipe điều khiển Windows theo dữ liệu sẵn có, không chờ đọc stdin.

PeekNamedPipe chỉ đọc khi có dữ liệu; tránh chờ I/O đồng bộ trên stdin trong
lúc DLL native của NumPy/SciPy/imageio đang nạp.
"""

import os
import time


def lines(stream, *, finished=None):
    if os.name != "nt":
        if finished is not None:
            yield from _posix_lines(stream, finished)
            return
        yield from stream
        return
    import ctypes
    import msvcrt
    from ctypes import wintypes

    try:
        handle = msvcrt.get_osfhandle(stream.fileno())
    except (AttributeError, OSError, ValueError):
        yield from stream
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetFileType.argtypes = [wintypes.HANDLE]
    kernel.GetFileType.restype = wintypes.DWORD
    if kernel.GetFileType(handle) != 3:  # FILE_TYPE_PIPE; giữ text I/O cho console/file.
        yield from stream
        return
    read = kernel.ReadFile
    read.argtypes = [
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    ]
    read.restype = wintypes.BOOL
    peek = kernel.PeekNamedPipe
    peek.argtypes = [
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPVOID,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    ]
    peek.restype = wintypes.BOOL
    chunk, count, pending = ctypes.create_string_buffer(4096), wintypes.DWORD(), b""
    available = wintypes.DWORD()
    while True:
        ok = peek(handle, None, 0, None, ctypes.byref(available), None)
        if ok and not available.value:
            if finished is not None and finished():
                if pending:
                    yield pending.decode("utf-8", errors="replace")
                return
            time.sleep(0.05)
            continue
        if ok:
            ok = read(handle, chunk, min(len(chunk), available.value), ctypes.byref(count), None)
        if not ok:
            error = ctypes.get_last_error()
            if error not in {109, 233}:  # Pipe đã đóng/ngắt kết nối: EOF bình thường.
                raise ctypes.WinError(error)
        if not ok or not count.value:
            if pending:
                yield pending.decode("utf-8", errors="replace")
            return
        pending += chunk.raw[: count.value]
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            yield line.decode("utf-8", errors="replace")


def _posix_lines(stream, finished):
    import select

    pending = b""
    while True:
        ready, _, _ = select.select([stream.fileno()], [], [], 0.05)
        if not ready:
            if not finished():
                continue
            break
        chunk = os.read(stream.fileno(), 4096)
        if not chunk:
            break
        pending += chunk
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            yield line.decode("utf-8", errors="replace")
    if pending:
        yield pending.decode("utf-8", errors="replace")
