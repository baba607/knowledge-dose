#!/usr/bin/env python3
"""YouTube thumbnail builder (1280x720) — rembg + Devanagari title.

Flow: take a frame from the built video (or a photo), try rembg to
lift the main subject off its background and place it on a dark
gradient card; when rembg is missing, fails, or its result is
unusable (subject covers almost nothing / almost everything), fall
back to the plain frame cropped to 16:9 with a dark band. The video
title is overlaid in Devanagari (Noto Sans Devanagari Bold) so it
stays readable at small sizes.

Everything here is best-effort: any failure returns None and the
build/upload continue without a thumbnail — a thumbnail never blocks
a post. rembg downloads its u2net model (~170MB) to ~/.u2net on
first use; the daily workflow caches that directory between runs.
The rembg import is LAZY (inside the function) so the module imports
fine on machines without rembg installed.
OLD vs NEW (2026-12-03): OLD = no thumbnail at all (YouTube auto-frame);
NEW = 1280x720 card, rembg cut-out jab chale warna plain frame —
behtar kyunki click-worthy thumbnail milta hai, aur na bane to purana
behaviour (bina thumbnail upload) hi chalta hai.
"""
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
FONT = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
FONT_FALLBACKS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _load_font(size):
    """Devanagari-capable bold font, else DejaVu Bold, else PIL's
    built-in bitmap font (Latin only, but never crashes)."""
    for path in (FONT,) + FONT_FALLBACKS:
        try:
            if os.path.exists(path):
                return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def extract_frame(video_path, out_path, at=2.0):
    """Grab one frame ~2s into the video (past the black first
    frames). Returns out_path, or None on any failure."""
    try:
        r = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", str(at), "-i",
             video_path, "-frames:v", "1", "-q:v", "2", out_path],
            capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or not os.path.exists(out_path) \
                or os.path.getsize(out_path) < 1000:
            return None
        return out_path
    except Exception as e:
        print(f"thumbnail: frame extract failed ({e})")
        return None


def _gradient_bg(w, h):
    """Dark vertical gradient card (top #23233a -> bottom #0b0b10)."""
    top = np.array([35, 35, 58], dtype=np.float32)
    bottom = np.array([11, 11, 16], dtype=np.float32)
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    arr = (top * (1 - t) + bottom * t).astype("uint8")
    arr = np.repeat(arr, w, axis=1)
    return Image.fromarray(arr, "RGB")


def _remove_bg(image):
    """rembg subject cut-out (RGBA with transparent background), or
    None when rembg is not installed or the call fails. Lazy import."""
    try:
        from rembg import remove
        return remove(image)
    except Exception as e:
        print(f"thumbnail: rembg unavailable ({e}) — plain photo")
        return None


def _subject_usable(rgba):
    """Is the cut-out a real subject? The alpha mask must cover a
    sensible part of the frame: <2% means rembg removed everything,
    >98% means it removed nothing (whole frame kept)."""
    try:
        alpha = np.asarray(rgba.split()[-1])
        frac = float((alpha > 10).mean())
        return 0.02 < frac < 0.98
    except Exception:
        return False


def _wrap_title(draw, text, font, max_w):
    """Title wrapped to lines that fit max_w pixels (at most 3)."""
    words = (text or "").split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:3]


def _draw_title(img, title):
    """Title bottom-left over a dark band, yellow-white, with a black
    stroke so it reads on any background. Returns the image."""
    title = (title or "").strip()
    if not title:
        return img
    draw = ImageDraw.Draw(img)
    band_h = 250
    band = img.crop((0, H - band_h, W, H))
    img.paste(band.point(lambda p: int(p * 0.55)), (0, H - band_h))
    font = _load_font(84)
    lines = _wrap_title(draw, title, font, W - 80)
    # Shrink until the lines fit (a long title must not overflow).
    size = getattr(font, "size", 84)
    while len(lines) > 2 and size > 44:
        size -= 8
        font = _load_font(size)
        lines = _wrap_title(draw, title, font, W - 80)
    y = H - 40 - len(lines) * 96
    for line in lines:
        draw.text((40, y), line, font=font, fill=(255, 214, 64),
                  stroke_width=3, stroke_fill=(0, 0, 0))
        y += 96
    return img


def compose_thumbnail(frame_path, title, out_path):
    """Build the 1280x720 thumbnail from a frame/photo. rembg cut-out
    on a gradient card when it works, plain 16:9 crop otherwise.
    Returns out_path, or None on any failure. Never raises."""
    try:
        frame = Image.open(frame_path).convert("RGB")
        cut = _remove_bg(frame.convert("RGBA"))
        if cut is not None and _subject_usable(cut):
            bg = _gradient_bg(W, H)
            # Subject on the right ~55%, full height, title on the left.
            subj = cut.copy()
            subj.thumbnail((760, H))
            bg.paste(subj, (W - subj.width - 20,
                            (H - subj.height) // 2), subj)
            img = bg
        else:
            # Plain fallback: centre-crop the frame to 16:9.
            w, h = frame.size
            target = W / H
            if w / h > target:
                nw = int(h * target)
                frame = frame.crop(((w - nw) // 2, 0, (w + nw) // 2, h))
            else:
                nh = int(w / target)
                frame = frame.crop((0, (h - nh) // 2, w, (h + nh) // 2))
            img = frame.resize((W, H))
        img = _draw_title(img, title)
        img.save(out_path, "JPEG", quality=88)
        print("thumbnail:", out_path)
        return out_path
    except Exception as e:
        print(f"thumbnail: compose failed ({e})")
        return None


def build_thumbnail(video_path=None, photo_path=None, title="",
                    out_path="thumbnail.jpg"):
    """Build thumbnail.jpg from a video frame (preferred) or a photo.
    Returns the output path, or None when nothing could be built.
    Never raises — callers treat None as 'no thumbnail, carry on'."""
    try:
        src = None
        tmp = None
        if video_path and os.path.exists(video_path):
            tmp = out_path + ".frame.jpg"
            src = extract_frame(video_path, tmp)
        elif photo_path and os.path.exists(photo_path):
            src = photo_path
        if not src:
            return None
        result = compose_thumbnail(src, title, out_path)
        return result
    except Exception as e:
        print(f"thumbnail: build failed ({e})")
        return None
    finally:
        try:
            if tmp and os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
