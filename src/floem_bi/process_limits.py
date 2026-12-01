"""Yerel işçi süreçlerinin Windows bellek ve yaşam süresi sınırları."""
import os


def windows_job(process, memory_bytes=2 * 1024**3):
    """İşlem belleği sınırını uygula ve ebeveyn kapandığında işçiyi sonlandır."""
    if os.name != "nt": return lambda: None
    import ctypes as c
    from ctypes import wintypes as w
    class Basic(c.Structure):
        _fields_ = [("process_time", c.c_longlong), ("job_time", c.c_longlong), ("flags", w.DWORD),
            ("min_working", c.c_size_t), ("max_working", c.c_size_t), ("active", w.DWORD),
            ("affinity", c.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]
    class Counters(c.Structure):
        _fields_ = [(name, c.c_ulonglong) for name in ["read_ops", "write_ops", "other_ops", "read_bytes", "write_bytes", "other_bytes"]]
    class Extended(c.Structure):
        _fields_ = [("basic", Basic), ("io", Counters), ("process_memory", c.c_size_t), ("job_memory", c.c_size_t), ("peak_process", c.c_size_t), ("peak_job", c.c_size_t)]
    api = c.WinDLL("kernel32", use_last_error=True)
    api.CreateJobObjectW.argtypes, api.CreateJobObjectW.restype = [c.c_void_p, w.LPCWSTR], w.HANDLE
    api.SetInformationJobObject.argtypes, api.SetInformationJobObject.restype = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD], w.BOOL
    api.AssignProcessToJobObject.argtypes, api.AssignProcessToJobObject.restype = [w.HANDLE, w.HANDLE], w.BOOL
    api.CloseHandle.argtypes, api.CloseHandle.restype = [w.HANDLE], w.BOOL
    handle = api.CreateJobObjectW(None, None)
    limits = Extended()
    limits.basic.flags = 0x2000 | 0x100
    limits.process_memory = memory_bytes
    if not handle or not api.SetInformationJobObject(handle, 9, c.byref(limits), c.sizeof(limits)) or not api.AssignProcessToJobObject(handle, int(process._handle)):
        if handle: api.CloseHandle(handle)
        raise RuntimeError("Windows işçi süreci için bellek sınırı kurulamadı.")
    return lambda: api.CloseHandle(handle)
