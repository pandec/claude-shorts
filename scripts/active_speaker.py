"""Work out who is speaking from mouth movement, for two-person shots.

There is no audio-to-face link in a mixed recording, so the speaker is found
visually: the mouth region of the person talking changes from frame to frame
far more than the rest of their face. For each speaker we measure motion in a
small patch around the mouth and subtract motion in a same-sized patch around
the nose (head movement, lighting flicker, compression noise affect both).

`plan_switches` then turns the two activity curves into a calm edit: cut to a
speaker only once they have clearly held the floor for a moment, and never cut
again too soon.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shorts_common import stream_frames  # noqa: E402

SAMPLE_FPS = 10.0
PATCH = (32, 24)  # width, height of the normalised patches


def _patch(gray, cx, cy, half_w, top, bottom):
    import cv2

    h, w = gray.shape[:2]
    x0, x1 = int(max(0, cx - half_w)), int(min(w, cx + half_w))
    y0, y1 = int(max(0, cy - top)), int(min(h, cy + bottom))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    patch = cv2.resize(gray[y0:y1, x0:x1], PATCH, interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(patch, (3, 3), 0).astype("float32")


def mouth_activity(clip_path, speaker_xs, match_distance=0.15):
    """Sample mouth activity for each speaker.

    speaker_xs: normalised x-centre of each speaker (from cluster_speakers).
    Returns (times, scores) where scores[i] is a list aligned with `times`
    for speaker i (None when a patch or previous observation is missing).
    """
    import cv2
    import numpy as np
    from facedet import FaceDetector

    detector = FaceDetector()
    times = []
    scores = [[] for _ in speaker_xs]
    previous = [None] * len(speaker_xs)  # (mouth_patch, nose_patch) per speaker

    for t, frame in stream_frames(clip_path, SAMPLE_FPS):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        height, width = gray.shape[:2]
        faces = detector.detect(frame)
        times.append(t)

        matches = {}
        used = set()
        pairs = sorted((abs(face["cx"] - cx), idx, j) for idx, cx in enumerate(speaker_xs)
                       for j, face in enumerate(faces))
        for distance, idx, j in pairs:
            if distance < match_distance and idx not in matches and j not in used:
                matches[idx] = faces[j]
                used.add(j)

        for idx in range(len(speaker_xs)):
            if idx not in matches:
                previous[idx] = None
                scores[idx].append(None)
                continue
            face = matches[idx]
            mx, my, mw = face["mouth"]
            nx, ny = face["nose"]
            half = max(6.0, mw * width * 0.8)
            # The mouth opens downwards, so the patch extends further below.
            mouth = _patch(gray, mx * width, my * height, half, half * 0.6, half * 1.0)
            nose = _patch(gray, nx * width, ny * height - half * 0.6, half, half * 0.8, half * 0.8)
            score = None
            if mouth is not None and nose is not None and previous[idx] is not None:
                prev_mouth, prev_nose = previous[idx]
                mouth_motion = float(np.mean(np.abs(mouth - prev_mouth)))
                head_motion = float(np.mean(np.abs(nose - prev_nose)))
                score = max(0.0, mouth_motion - head_motion)
            previous[idx] = (mouth, nose) if mouth is not None and nose is not None else None
            scores[idx].append(score)
    return times, scores


def audio_gate(clip_path, times):
    """Clip-relative RMS gate. Silence rejects a switch; missing audio leaves visual scoring on."""
    import numpy as np

    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", clip_path, "-map", "0:a:0",
         "-af", "aresample=8000:async=1:first_pts=0", "-ac", "1", "-ar", "8000",
         "-f", "f32le", "-"], capture_output=True)
    if result.returncode or not result.stdout:
        return None
    pcm = np.frombuffer(result.stdout, dtype="<f4")
    energy = []
    for t in times:
        block = pcm[round(t * 8000):round((t + 1 / SAMPLE_FPS) * 8000)]
        energy.append(float(np.sqrt(np.mean(block ** 2))) if len(block) else 0.0)
    threshold = max(0.0001, float(np.percentile(energy, 90)) * 0.06) if energy else 0
    return [e > threshold for e in energy]


def plan_switches(times, scores, min_hold=1.5, confirm=0.4, lead=1.3, audible=None):
    """Decide which speaker is on screen over time.

    Returns (switches, confidence):
      switches    [(t, speaker_index)] starting at t=0, one entry per cut
      confidence  fraction of the clip where one speaker was clearly ahead
    """
    if not times or len(scores) < 2:
        return [(0.0, 0)], 0.0

    a, b = scores[:2]
    peaks = sorted(max(x, y) for x, y in zip(a, b) if x is not None and y is not None)
    floor = max(0.5, peaks[len(peaks) // 2] * 0.35) if peaks else 0.5

    leaders = []
    for i, (x, y) in enumerate(zip(a, b)):
        if (x is None or y is None or max(x, y) <= floor
                or (audible is not None and not audible[i])):
            leaders.append(None)
        elif x >= y * lead:
            leaders.append(0)
        elif y >= x * lead:
            leaders.append(1)
        else:
            leaders.append(None)

    decisive = [leader for leader in leaders if leader is not None]
    confidence = len(decisive) / len(leaders)
    if not decisive:
        return [(0.0, 0)], 0.0

    current = decisive[0]
    switches = [(0.0, current)]
    last_switch = 0.0
    challenger_since = None
    for i, (t, leader) in enumerate(zip(times, leaders)):
        if i and t - times[i - 1] > 1.5 / SAMPLE_FPS:
            challenger_since = None
        if leader is None or leader == current:
            challenger_since = None
            continue
        if challenger_since is None:
            challenger_since = t
        if t - challenger_since >= confirm and t - last_switch >= min_hold:
            # Cut at the moment they started, but not inside the previous hold.
            cut_at = max(challenger_since, last_switch + min_hold)
            current, last_switch, challenger_since = leader, cut_at, None
            switches.append((round(cut_at, 2), current))
    return switches, round(confidence, 3)
