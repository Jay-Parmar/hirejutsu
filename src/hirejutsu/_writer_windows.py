"""Start the writer in a private Windows job before it can launch children."""

import _winapi
import ctypes
import msvcrt
import os
import subprocess
from contextlib import ExitStack, contextmanager
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR, LPVOID

CREATE_SUSPENDED = 0x00000004
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.CreateJobObjectW.argtypes = [LPVOID, LPCWSTR]
kernel.CreateJobObjectW.restype = HANDLE
kernel.AssignProcessToJobObject.argtypes = [HANDLE, HANDLE]
kernel.AssignProcessToJobObject.restype = BOOL
kernel.ResumeThread.argtypes = [HANDLE]
kernel.ResumeThread.restype = DWORD
kernel.TerminateJobObject.argtypes = [HANDLE, DWORD]
kernel.TerminateJobObject.restype = BOOL


def _start(command, source, sink):
    # Popen closes the primary thread handle before we can resume it.
    with ExitStack() as stack:
        null = stack.enter_context(open(os.devnull, "wb"))
        current = _winapi.GetCurrentProcess()
        handles = []
        for stream in (source, sink, null):
            handle = _winapi.DuplicateHandle(current, msvcrt.get_osfhandle(stream.fileno()), current,
                                             0, True, _winapi.DUPLICATE_SAME_ACCESS)
            stack.callback(_winapi.CloseHandle, handle)
            handles.append(handle)
        info = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESTDHANDLES,
                                      hStdInput=handles[0], hStdOutput=handles[1], hStdError=handles[2],
                                      lpAttributeList={"handle_list": handles})
        return _winapi.CreateProcess(None, subprocess.list2cmdline(command), None, None, True,
                                     CREATE_SUSPENDED, None, None, info)


@contextmanager
def writer_process(command, source, sink):
    """Keep the job handle until the reply has been collected or rejected."""
    with ExitStack() as stack:
        job = kernel.CreateJobObjectW(None, None)
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        stack.callback(_winapi.CloseHandle, job)
        process, thread, _, _ = _start(command, source, sink)
        stack.callback(_winapi.CloseHandle, process)
        stack.callback(_winapi.CloseHandle, thread)

        def wait(timeout):
            if _winapi.WaitForSingleObject(process, int(timeout * 1000)) == _winapi.WAIT_TIMEOUT:
                raise subprocess.TimeoutExpired(command, timeout)
            return _winapi.GetExitCodeProcess(process)

        assigned = False
        try:
            assigned = kernel.AssignProcessToJobObject(job, process)
            if not assigned or kernel.ResumeThread(thread) == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())
            yield wait
        finally:
            if not assigned:
                _winapi.TerminateProcess(process, 1)
            elif not kernel.TerminateJobObject(job, 1):
                raise ctypes.WinError(ctypes.get_last_error())
            _winapi.WaitForSingleObject(process, _winapi.INFINITE)
