"""Report local YOLO runtime availability without fetching weights or faking benchmarks."""

from __future__ import annotations

import argparse
import json
import platform
import time
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path)
    parser.add_argument("--iterations", type=int, default=30)
    args = parser.parse_args()
    result: dict[str, object] = {
        "platform": platform.platform(),
        "device": "CPU",
        "model_present": bool(args.model and args.model.is_file()),
        "inference_benchmark": False,
        "reason": "no local model supplied; no weights are downloaded",
    }
    if args.model and args.model.is_file():
        try:
            import onnxruntime as ort
        except ImportError:
            result["reason"] = "onnxruntime is not installed in this environment"
        else:
            session = ort.InferenceSession(str(args.model), providers=["CPUExecutionProvider"])
            result.update({"runtime": ort.__version__, "inputs": [x.name for x in session.get_inputs()],
                           "inference_benchmark": False,
                           "reason": "model-specific input tensor/preprocessing is unknown"})
    result["iterations_requested"] = args.iterations
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
