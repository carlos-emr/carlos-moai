# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Optional CPU OCR for verifying individual date regions detected by Tesseract."""

import hashlib
import re
import string
from functools import lru_cache
from itertools import groupby
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
import yaml
from PIL import Image
from tesserocr import RIL

cv2.setNumThreads(1)
ort.disable_telemetry_events()
ort.set_default_logger_severity(3)

FILES = {
    "paddle.onnx": "7888113072263cb471b93f66dd5e2ad70548dc526fa1ace760d0d973dd121498",
    "paddle.yml": "0bbe984570f597af3638e50bdf2e8276f3ab26a61966096538b3b0d1849f5c84",
    "doctr.onnx": "d89bbd3e732261c341c4cd50e3ad879233c852062866fd55b32c7d431dce301d",
}


def straighten(image):
    grey = np.asarray(image.convert("L"))
    h, w = grey.shape
    # Ignore short strokes. Estimate skew from long page rules and table edges.
    small = cv2.resize(grey, (min(w, 1200), max(1, round(h * min(w, 1200) / w))))
    width = small.shape[1]
    lines = cv2.HoughLinesP(
        cv2.Canny(small, 70, 180),
        1,
        np.pi / 720,
        80,
        minLineLength=width * 0.35,
        maxLineGap=12,
    )
    if lines is None:
        return image
    angles = [
        np.degrees(np.arctan2(y2 - y1, x2 - x1))
        for x1, y1, x2, y2 in lines[:, 0]
        if x2 - x1 > width * 0.35
    ]
    if not angles:
        return image
    angle = float(np.median(angles))
    if not 0.15 < abs(angle) < 6:
        return image
    # OCR only. The evidence image remains the original rendering.
    return Image.fromarray(
        cv2.warpAffine(
            grey,
            cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1),
            (w, h),
            borderValue=255,
        )
    )


def verified(root, name):
    blob = (Path(root) / name).read_bytes()
    if hashlib.sha256(blob).hexdigest() != FILES[name]:
        raise ValueError("Unexpected local OCR weights")
    return blob


@lru_cache(maxsize=2)
def recognizer(root, engine):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = opts.inter_op_num_threads = 1
    opts.log_severity_level = 3
    session = ort.InferenceSession(
        verified(root, engine + ".onnx"), opts, providers=["CPUExecutionProvider"]
    )
    if engine == "paddle":
        vocab = (
            [""]
            + yaml.safe_load(verified(root, "paddle.yml"))["PostProcess"]["character_dict"]
            + [" "]
        )
    else:
        # docTR CRNN MobileNet V3 Small, French alphabet with trailing CTC blank.
        vocab = list(
            string.digits
            + string.ascii_letters
            + string.punctuation
            + "°£€¥¢฿àâéèêëîïôùûüçÀÂÉÈÊËÎÏÔÙÛÜÇ"
        ) + [""]
    if len(vocab) != session.get_outputs()[0].shape[-1]:
        raise ValueError("OCR alphabet mismatch")
    return session, vocab


def read_crop(crop, engine, root):
    session, vocab = recognizer(root, engine)
    if engine == "paddle":
        w = min(320, round(48 * crop.width / crop.height))
        array = np.zeros((48, 320, 3), np.float32)
        array[:, :w] = cv2.resize(np.asarray(crop), (w, 48)).astype(np.float32) / 127.5 - 1
    else:
        array = cv2.resize(np.asarray(crop), (128, 32)).astype(np.float32) / 255
        array = (array - [0.694, 0.695, 0.693]) / [0.299, 0.296, 0.301]
    inputs = np.ascontiguousarray(array.transpose(2, 0, 1)[None], dtype=np.float32)
    output = session.run(None, {session.get_inputs()[0].name: inputs})[0][0]
    return "".join(vocab[i] for i, _ in groupby(output.argmax(-1))).strip()[:32]


def corroborate(api, image, root):
    regions = []
    it = api.GetIterator()
    line = ""
    if it is None:
        return regions
    for _ in range(4000):
        if it.IsAtBeginningOf(RIL.TEXTLINE):
            line = it.GetUTF8Text(RIL.TEXTLINE).strip()[:300]
        if it.Empty(RIL.WORD):
            if not it.Next(RIL.WORD):
                break
            continue
        raw = it.GetUTF8Text(RIL.WORD).strip()
        if re.fullmatch(r"\d{4}[-./]\d{2}[-./]\d{2}", raw) and re.search(
            r"(?i)\b(?:date|study|service|examen|exam|collected|collection|prélèvement|observed|dob|naissance)\b",
            line,
        ):
            x, y, right, bottom = it.BoundingBox(RIL.WORD)
            m = max(2, round((bottom - y) * 0.18))
            region = image.crop(
                (
                    max(0, x - m),
                    max(0, y - m),
                    min(image.width, right + m),
                    min(image.height, bottom + m),
                )
            ).convert("RGB")
            if region.width > region.height > 4:
                regions.append(
                    dict(
                        line=line,
                        raw=raw,
                        **{name: read_crop(region, name, root) for name in ("paddle", "doctr")},
                    )
                )
        if len(regions) >= 12 or not it.Next(RIL.WORD):
            break
    return regions
