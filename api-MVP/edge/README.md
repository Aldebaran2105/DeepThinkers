# OportunIA edge worker

Isolated from the API environment. Install dependencies from `requirements.txt` only in an edge-specific environment. No model weights are bundled or downloaded.

Run `python -m edge_worker --mode IMAGE_REPLAY --source /path/to/image` (or `VIDEO_REPLAY` / `LIVE_CAMERA`). Replay and camera inputs are opt-in; camera access should be authorized and locally configured. The bounded queue retains only the newest frame. Tracks and detections exist only in process memory; this worker never writes snapshots.

`onnxruntime` is the intended CPU inference adapter; the adapter refuses to start without an explicitly supplied local ONNX model. Inference is not implemented or benchmarked absent weights. Ultralytics/YOLO licensing may impose AGPL-3.0 obligations or require a commercial license; check the exact code and weight licenses before deployment. ONNX Runtime itself does not grant rights to model weights.
