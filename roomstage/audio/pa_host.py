"""Dedicated single-threaded COM actor for PortAudio (PyAudioWPatch) WASAPI operations.

Windows WASAPI inside PortAudio binds internal COM interfaces (IMMDeviceEnumerator,
IAudioClient) to the exact thread that called Pa_Initialize(). Calling PyAudio()
concurrently from multiple threads causes native access violations, and calling
pa.open()/start_stream() from a different thread than Pa_Initialize() fails with
OSError [Errno -9999] Unanticipated host error.

This actor executes ALL PortAudio control operations (initialize, enumerate, open,
start, stop, close, terminate) on a single dedicated daemon thread with COM initialized,
while audio callbacks run concurrently on PortAudio's own real-time WASAPI threads.
"""

from __future__ import annotations

import atexit
import concurrent.futures
import logging
import queue
import threading
from typing import Any, Callable, Optional, TypeVar

try:
    import pyaudiowpatch as pyaudio
except ImportError:  # pragma: no cover
    pyaudio = None

logger = logging.getLogger(__name__)
T = TypeVar("T")


class PortAudioHost:
    """Thread-safe single-thread COM actor managing the process-wide PyAudio instance."""

    def __init__(self) -> None:
        self._cmd_q: queue.Queue[Optional[tuple[Callable[[Any], Any], concurrent.futures.Future]]] = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._start_lock = threading.Lock()
        self._pa: Any = None
        self._open_streams: int = 0
        self._stopped: bool = False
        atexit.register(self.shutdown)

    @property
    def available(self) -> bool:
        return pyaudio is not None

    def _ensure_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        with self._start_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stopped = False
            self._thread = threading.Thread(
                target=self._actor_loop,
                name="RoomStage-PortAudio-COM",
                daemon=True,
            )
            self._thread.start()

    def _ensure_pa_on_actor(self) -> Any:
        if pyaudio is None:
            raise RuntimeError("PyAudioWPatch 未安装或不可用")
        if self._pa is None:
            self._pa = pyaudio.PyAudio()
        return self._pa

    def _actor_loop(self) -> None:
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            pass

        try:
            while True:
                item = self._cmd_q.get()
                if item is None:
                    break
                fn, fut = item
                if fut.cancelled():
                    continue
                try:
                    res = fn(self)
                    fut.set_result(res)
                except Exception as exc:
                    fut.set_exception(exc)
        finally:
            if self._pa is not None:
                try:
                    self._pa.terminate()
                except Exception:
                    pass
                self._pa = None

    def _submit(self, fn: Callable[["PortAudioHost"], T]) -> T:
        if pyaudio is None:
            raise RuntimeError("PyAudioWPatch 未安装或不可用")
        self._ensure_thread()
        fut: concurrent.futures.Future[T] = concurrent.futures.Future()
        self._cmd_q.put((fn, fut))
        return fut.result(timeout=10.0)

    def refresh_if_idle(self) -> None:
        """Re-initialize PortAudio to discover hot-plugged devices ONLY when no streams are open."""
        if pyaudio is None:
            return

        def _refresh(host: PortAudioHost) -> None:
            if host._open_streams > 0:
                return
            if host._pa is not None:
                try:
                    host._pa.terminate()
                except Exception:
                    pass
                host._pa = None
            host._pa = pyaudio.PyAudio()

        self._submit(_refresh)

    def run_locked(self, fn: Callable[[Any], T]) -> T:
        """Execute a PortAudio metadata/query callback on the dedicated COM thread."""
        return self._submit(lambda host: fn(host._ensure_pa_on_actor()))

    def open_stream(self, **kwargs: Any) -> Any:
        """Open (and optionally start) a PortAudio stream on the dedicated COM thread."""

        def _open(host: PortAudioHost) -> Any:
            pa = host._ensure_pa_on_actor()
            stream = pa.open(**kwargs)
            host._open_streams += 1
            return stream

        return self._submit(_open)

    def start_stream(self, stream: Any) -> None:
        """Start an opened PortAudio stream on the dedicated COM thread."""
        if stream is None:
            return
        self._submit(lambda _host: stream.start_stream())

    def close_stream(self, stream: Any) -> None:
        """Stop and close a PortAudio stream safely on the dedicated COM thread."""
        if stream is None:
            return

        def _close(host: PortAudioHost) -> None:
            try:
                if stream.is_active():
                    stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
            host._open_streams = max(0, host._open_streams - 1)

        try:
            self._submit(_close)
        except Exception:
            pass

    def shutdown(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        if self._thread is not None and self._thread.is_alive():
            self._cmd_q.put(None)
            self._thread.join(timeout=2.0)


pa_host = PortAudioHost()
