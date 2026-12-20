# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Bounded local rereads of dates, patient panels, fax stamps and routing fields."""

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
from PIL import Image, ImageOps
from tesserocr import PSM, RIL, PyTessBaseAPI

cv2.setNumThreads(1)
ort.disable_telemetry_events()
ort.set_default_logger_severity(3)

FILES = {
    "paddle.onnx": "7888113072263cb471b93f66dd5e2ad70548dc526fa1ace760d0d973dd121498",
    "paddle.yml": "0bbe984570f597af3638e50bdf2e8276f3ab26a61966096538b3b0d1849f5c84",
    "doctr.onnx": "d89bbd3e732261c341c4cd50e3ad879233c852062866fd55b32c7d431dce301d",
}

# Locate a compact group of labels, independent of page position, form or language.
# These hints can trigger a reread. Only the field parser can establish an identifier.
ANCHORS = re.compile(
    r"(?i)\b(?:(?P<name>pat[il]ent)|(?P<birth>dob|birth|naissance)|"
    r"(?P<card>ohip|hin|phn|phin|medicare|health|uli|hsn|msi|mcp|hcn|ramq|yhcip))\b"
)


def patient_panel(api, image):
    it = api.GetIterator()
    if it is None:
        return None
    labels = []
    for _ in range(4000):
        if not it.Empty(RIL.WORD):
            if match := ANCHORS.search(it.GetUTF8Text(RIL.WORD)):
                _, y, _, bottom = it.BoundingBox(RIL.WORD)
                if 8 <= bottom - y <= 80:
                    labels.append((y, bottom, match.lastgroup))
        if len(labels) >= 48 or not it.Next(RIL.WORD):
            break
    labels.sort()
    for top, bottom, _ in labels:
        group = [item for item in labels if top <= item[0] <= top + 4 * (bottom - top)]
        if len({item[2] for item in group}) < 2:
            continue
        height = int(np.median([b - y for y, b, _ in group]))
        # Include the adjacent row when the first pass split the table into columns.
        start = max(0, top - height)
        end = min(
            image.height, max(max(b for _, b, _ in group) + height, top + round(4.6 * height))
        )
        if image.width > 3200 or end - start > 480:
            return None
        return image.crop((0, start, image.width, end)).convert("L")
    return None


@lru_cache(maxsize=2)
def block_reader(directory, language):
    return PyTessBaseAPI(path=directory, lang=language, psm=PSM.SINGLE_BLOCK)


def patient_readings(api, image, directory, root):
    """Reread the same pixels twice, without changing page text or the saved image."""
    if not (Path(directory) / "fra.traineddata").is_file():
        return {}
    panel = patient_panel(api, image)
    if panel is None:
        return {}
    pixels = np.array(panel)
    # Suppress isolated specks and long table rules in this copy only.
    _, parts, stats, _ = cv2.connectedComponentsWithStats((pixels < 180).astype("uint8"))
    noise = (stats[:, 4] < 4) | (stats[:, 2] > panel.width / 5) | (stats[:, 3] > panel.height * 0.7)
    noise[0] = False
    pixels[noise[parts]] = 255
    cleaned = Image.fromarray(pixels)
    enlarged = cleaned.resize((round(panel.width * 1.4), round(panel.height * 1.4)))
    readings = []
    for lang, crop in (("fra", cleaned), ("fra+eng", enlarged)):
        reader = block_reader(directory, lang)
        reader.SetImage(crop)
        text = reader.GetUTF8Text().strip()
        if not text or len(text) > 2000:
            return {}
        readings.append(text)
    checks = corroborate(block_reader(directory, "fra"), cleaned, root, panel=True)
    return {"readings": readings, "checks": checks}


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


def corroborate(api, image, root, *, panel=False):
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
        if panel:
            # Bind both independent readings to one word in the same labelled line.
            selected = (
                5 <= len(raw) <= 24
                and sum(c.isdecimal() for c in raw) >= 3
                and ANCHORS.search(line)
            )
        else:
            selected = re.fullmatch(r"\d{4}[-./]\d{2}[-./]\d{2}", raw) and re.search(
                r"(?i)\b(?:date|study|service|examen|exam|collected|collection|prélèvement|observed|dob|naissance)\b",
                line,
            )
        if selected:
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


def _header(image, root):
    """Read a compact corner stamp, discarding isolated specks and horizontal rules."""
    width, height = image.size
    corner = image.crop((width * 3 // 4, 0, width, height // 20)).convert("L")
    if not (80 <= corner.width <= 800 and 18 <= corner.height <= 180):
        return {}
    pixels = np.asarray(corner)
    # Try light and dark strokes. A different numeric reading is never a vote.
    counts = set()
    for threshold in (165, 110):
        ink = (pixels < threshold).astype("uint8")
        rule = np.ones((1, max(22, corner.width // 10)), "uint8")
        ink[cv2.morphologyEx(ink, cv2.MORPH_OPEN, rule) > 0] = 0
        _, parts, stats, _ = cv2.connectedComponentsWithStats(ink)
        noise = (stats[:, 4] < 7) | (stats[:, 3] < 3) | (stats[:, 2] > 45) | (stats[:, 3] > 40)
        noise[0] = True
        cleaned = pixels.copy()
        cleaned[noise[parts]] = 255
        bounds = Image.fromarray((cleaned < 170).astype("uint8")).getbbox()
        if not bounds:
            continue
        x, y, right, bottom = bounds
        if not 3 * (bottom - y) < right - x < 12 * (bottom - y):
            continue
        region = (
            Image.fromarray(cleaned)
            .crop(
                (
                    max(0, x - 6),
                    max(0, y - 6),
                    min(right + 6, corner.width),
                    min(bottom + 6, corner.height),
                )
            )
            .convert("RGB")
        )
        reads = {name: read_crop(region, name, root) for name in ("paddle", "doctr")}
        for text in reads.values():
            counts.update((int(i), int(n)) for i, n in re.findall(r"(\d+)/(\d+)", text))
        if len(counts) > 1:
            return {}
        if all(s.casefold().startswith("page") for s in reads.values()):
            return reads
    return {}


def _table_mark(words, image, root):
    """A single glyph in an aligned A/B/C column can look like a second CC."""
    if len(words) != 3 or [w[0] for w in words[:2]] != ["A", "B"]:
        return ""
    (_, a, u, ar, _), (_, b, v, br, _), (_, x, y, right, bottom) = words
    size = max(ar - a, br - b)
    if not (0 < size <= 90 and 0 < right - x <= 2 * size and 0 < bottom - y <= 3 * size):
        return ""
    if not (
        u < v < y
        and abs(x - a) <= size / 2
        and abs(x - b) <= size / 2
        and abs((y - v) - (v - u)) <= size
    ):
        return ""
    glyph = image.crop((x, y, right, bottom)).convert("L")
    ink = (np.asarray(glyph) < 175).astype("uint8")
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink)
    if count < 2:
        return ""
    tight = Image.fromarray(255 - ink * 255).crop(Image.fromarray(ink).getbbox())
    crop = ImageOps.expand(tight, 2, 255).convert("RGB")
    mark = read_crop(crop, "paddle", root).casefold()
    # Connected component zero is the background. Only a single narrow
    # glyph can clear a possible CC. Two glyphs can raise a new concern.
    if count == 2 and stats[1, 2] <= size * 1.25 and mark == "c":
        return "C"
    if count > 2 and (mark == "cc" or read_crop(crop, "doctr", root).casefold() == "cc"):
        return "CC"
    return ""


def _dropout(crop):
    """A missing scan line crosses the entire number, possibly at a slight skew."""
    ink = np.asarray(crop.convert("L")) < 165
    h, w = ink.shape
    if not (8 <= h <= 60 and h < w <= 300):
        return False
    for slope in range(-(h // 4), h // 4 + 1):
        offsets = np.rint(np.linspace(0, slope, w)).astype(int)
        rows = np.arange(2 - offsets.min(), h - 2 - offsets.max())
        if (~ink[rows[:, None] + offsets, np.arange(w)].any(axis=1)).any():
            return True
    return False


def fax_evidence(api, image, root, requested):
    """Bind optional rereads to their original words. Preserve all first-pass text."""
    stamp, candidate, table = requested
    result = {}
    header = _header(image, root) if stamp else {}
    if header:
        result["faxHeader"] = header
    if not (candidate or table or header):
        return result
    it = api.GetIterator()
    if it is None:
        return result
    starts = []
    name = None
    for _ in range(4000):
        first = it.IsAtBeginningOf(RIL.TEXTLINE)
        if not it.Empty(RIL.WORD):
            word = it.GetUTF8Text(RIL.WORD).strip()
            x, y, right, bottom = it.BoundingBox(RIL.WORD)
            if first:
                line = it.GetUTF8Text(RIL.TEXTLINE).strip()
                name = candidate if candidate and line.endswith(candidate[0]) else None
                if table:
                    starts = [*starts[-2:], (word, x, y, right, bottom)]
                    if line == table[1] and word == line.split()[0]:
                        mark = _table_mark(starts, image, root)
                        if mark == "C" and word == "Cc":
                            result["tableLabel"] = line
                        elif mark == "CC" and word != "Cc":
                            result["possibleCopy"] = True
            digits = (
                header
                and x >= image.width * 3 // 4
                and bottom <= image.height // 20
                and re.fullmatch(r"\d\d/\d\d", word)
            )
            if (
                (digits or (name and word == name[2] and len(word) <= 32))
                and 4 < bottom - y <= 90
                and 3 < right - x <= 400
            ):
                m = max(2, round((bottom - y) * 0.14))
                crop = image.crop((x - m, y - m, right + m, bottom + m)).convert("RGB")
                reads = [read_crop(crop, engine, root) for engine in ("paddle", "doctr")]
                if digits:
                    dropout = _dropout(image.crop((x, y, right, bottom)))
                    header.update(raw=word, dropout=dropout, digits=reads)
                else:
                    result["copyName"] = dict(original=name[1], readings=reads)
                    name = None
        if not it.Next(RIL.WORD):
            break
    return result
