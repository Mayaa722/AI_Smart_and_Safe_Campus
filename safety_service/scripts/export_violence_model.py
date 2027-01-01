"""Turns the S3D violence model and the people counter into OpenVINO models, once. The service then uses them.

Run from the safety_service folder:
    python scripts/export_violence_model.py             S3D (backup) and the people counter
    python scripts/export_violence_model.py --people    only the people counter: the mnv4 model is already converted

It checks the SHA-256 of both model files, writes s3d_violence_openvino/s3d_violence.xml and .bin (about 32 MB)
next to them, and compares the two models on random input. Nothing is written when a file is wrong.
The people counter goes to yolo11n_openvino_model/ (about 10 MB).
"""
import shutil
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import violence_s3d as s3d  # noqa: E402
from config import settings  # noqa: E402
from violence import CHECKPOINT_FILE, OPENVINO_FILE, PEOPLE_FILE, load_checkpoint, need, sha256, torch_logit  # noqa: E402

SHAPE = (1, 3, 16, 224, 224)
MAX_DIFFERENCE = 0.001


def main(folder: Path = settings.violence_model_dir, only_people: bool = False) -> None:
    need(folder / PEOPLE_FILE)
    if sha256(folder / PEOPLE_FILE) != s3d.YOLO_SHA256:
        raise SystemExit(f"{PEOPLE_FILE} is not the expected model file (wrong SHA-256).")
    if shutil.disk_usage(folder).free < 200_000_000:
        raise SystemExit("Less than 200 MB free on this drive. Make some space first.")
    if only_people:
        return export_people(folder)
    import openvino as ov
    import torch
    need(folder / CHECKPOINT_FILE)
    model = load_checkpoint(folder / CHECKPOINT_FILE)
    # The handoff converts by tracing, which newer PyTorch versions no longer have. torch.export gives the same model.
    converted = ov.convert_model(torch.export.export(model, (torch.zeros(*SHAPE),)))
    converted.inputs[0].get_tensor().set_names({"rgb"})
    converted.reshape({"rgb": list(SHAPE)})
    target = folder / OPENVINO_FILE
    target.parent.mkdir(exist_ok=True)
    ov.save_model(converted, target, compress_to_fp16=False)
    fast = ov.Core().compile_model(str(target), "CPU")
    worst = 0.0
    for seed in range(5):
        rgb = np.random.default_rng(seed).normal(size=SHAPE).astype(np.float32)
        ours = s3d.calibrate_logit(float(fast({"rgb": rgb})[0].reshape(-1)[0]))[1]
        worst = max(worst, abs(ours - s3d.calibrate_logit(torch_logit(model, rgb))[1]))
    if worst >= MAX_DIFFERENCE:
        raise SystemExit(f"OpenVINO and PyTorch differ by {worst:.6f}. Do not use this export.")
    print(f"Saved {target}\nBiggest difference between OpenVINO and PyTorch: {worst:.7f}")
    export_people(folder)


def export_people(folder: Path) -> None:
    """dynamic: pictures keep their own shape, as with the original file. A fixed square finds other people."""
    from ultralytics import YOLO
    print(f"Saved {YOLO(str(folder / PEOPLE_FILE)).export(format='openvino', imgsz=s3d.YOLO_IMGSZ, dynamic=True)}")


if __name__ == "__main__":
    main(only_people="--people" in sys.argv[1:])
