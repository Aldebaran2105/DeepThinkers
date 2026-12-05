from __future__ import annotations

import argparse
from enum import StrEnum
from pathlib import Path
from queue import Full, Queue
from threading import Event, Thread
from typing import Protocol


class Mode(StrEnum):
    IMAGE_REPLAY = "IMAGE_REPLAY"
    VIDEO_REPLAY = "VIDEO_REPLAY"
    LIVE_CAMERA = "LIVE_CAMERA"


class Detector(Protocol):
    def detect(self, frame: object) -> list[object]: ...


class LatestFrameBuffer:
    """A bounded, drop-oldest buffer; default capacity is one newest frame."""

    def __init__(self, capacity: int = 1) -> None:
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self._queue: Queue[object] = Queue(maxsize=capacity)

    def put(self, frame: object) -> None:
        try:
            self._queue.put_nowait(frame)
        except Full:
            self._queue.get_nowait()
            self._queue.put_nowait(frame)

    def get(self, timeout: float | None = None) -> object:
        return self._queue.get(timeout=timeout)


class OnnxYoloDetector:
    """Explicit-local-model adapter; preprocessing/postprocessing are model-specific."""

    def __init__(self, model_path: Path) -> None:
        if not model_path.is_file():
            raise FileNotFoundError("provide an authorized local ONNX model; no weights are fetched")
        try:
            import onnxruntime
        except ImportError as exc:
            raise RuntimeError("install optional onnxruntime in the edge environment") from exc
        self.session = onnxruntime.InferenceSession(
            str(model_path), providers=["CPUExecutionProvider"]
        )
        raise NotImplementedError("YOLO tensor preprocessing/postprocessing depends on model metadata")

    def detect(self, frame: object) -> list[object]:
        raise NotImplementedError


def open_source(mode: Mode, source: str) -> object:
    import cv2

    if mode is Mode.IMAGE_REPLAY:
        image = cv2.imread(source)
        if image is None:
            raise ValueError("image replay source is unreadable")
        return iter((image,))
    capture = cv2.VideoCapture(0 if mode is Mode.LIVE_CAMERA else source)
    if not capture.isOpened():
        capture.release()
        raise ValueError("video source could not be opened")

    def frames() -> object:
        try:
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                yield frame
        finally:
            capture.release()

    return frames()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=[mode.value for mode in Mode], required=True)
    parser.add_argument("--source", required=True, help="local file or camera index (camera mode)")
    args = parser.parse_args()
    mode = Mode(args.mode)
    source = args.source
    if mode is Mode.LIVE_CAMERA and source != "0":
        parser.error("LIVE_CAMERA currently supports camera index 0 only")
    buffer = LatestFrameBuffer()
    stop = Event()

    def capture() -> None:
        for frame in open_source(mode, source):
            if stop.is_set():
                break
            buffer.put(frame)

    thread = Thread(target=capture, daemon=True)
    thread.start()
    try:
        # Capture/replay plumbing only; attach an authorized detector explicitly.
        while thread.is_alive():
            try:
                buffer.get(timeout=0.1)
            except Exception:
                continue
    except KeyboardInterrupt:
        stop.set()
    thread.join(timeout=2)


if __name__ == "__main__":
    main()
