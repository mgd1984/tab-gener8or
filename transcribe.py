"""Single-line transcription. Times are seconds, pitches are MIDI numbers."""

from functools import lru_cache
from io import BytesIO
from math import gcd
from pathlib import Path

import numpy as np
import onnxruntime as ort
import soundfile as sf
from scipy import signal, ndimage, fft

ort.disable_telemetry_events()
SR = 22050
HOP = 256
MAX_SECONDS = 90
TUNINGS = {
    "Guitar": (64, 59, 55, 50, 45, 40),
    "Drop D": (64, 59, 55, 50, 45, 38),
    "Bass": (43, 38, 33, 28),
}
FRETS = 22


def decode(data):
    try:
        with sf.SoundFile(BytesIO(data)) as f:
            rate = f.samplerate
            if f.channels > 2 or not 8000 <= rate <= 192000:
                raise ValueError("Choose a mono or stereo recording at 8–192 kHz.")
            if f.frames > rate * MAX_SECONDS:
                raise ValueError(
                    f"Trim the recording to {MAX_SECONDS} seconds or less."
                )
            samples = f.read(rate * MAX_SECONDS, dtype="float32", always_2d=True)
    except (sf.LibsndfileError, TypeError) as err:
        raise ValueError(
            "Couldn’t read that recording. Try exporting it as a WAV."
        ) from err
    if len(samples) < rate * 0.2 or not np.isfinite(samples).all():
        raise ValueError("Choose a recording with at least 0.2 seconds of clear audio.")
    mono = samples.mean(axis=1)
    mono -= mono.mean()
    peak = np.max(np.abs(mono))
    if peak < 0.0001:
        raise ValueError("No sound detected. Check the input level and try again.")
    d = gcd(rate, SR)
    return signal.resample_poly(mono / peak * 0.85, SR // d, rate // d).astype(
        "float32"
    )


@lru_cache(maxsize=1)
def model():
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    return ort.InferenceSession(
        str(Path(__file__).parent / "model/nmp.onnx"),
        opts,
        providers=["CPUExecutionProvider"],
    )


def predictions(x):
    # Basic Pitch has 172 frames per window. Trim unreliable edges and keep
    # window starts exactly 142 hops apart to avoid drift in long recordings.
    session = model()
    count = (len(x) + HOP - 1) // HOP
    audio = np.pad(x, (15 * HOP, 43844))
    chunks = []
    for frame in range(0, count, 142):
        start = frame * HOP
        window = audio[start : start + 43844].reshape(1, -1, 1)
        scores, attacks = session.run(
            ["StatefulPartitionedCall:1", "StatefulPartitionedCall:2"],
            {session.get_inputs()[0].name: window},
        )
        chunks.append(np.stack((scores[0, 15:-15], attacks[0, 15:-15])))
    return np.concatenate(chunks, axis=1)[:, :count]


def periodicity(x, low, high):
    """Normalized autocorrelation peaks check the model against string vibration."""
    # Bass needs a longer window to fit three cycles of its lowest note.
    size = 2048 if low < 38 else 1024
    padded = np.pad(x, size // 2)
    frames = np.lib.stride_tricks.sliding_window_view(padded, size)[::HOP]
    frames = frames[: (len(x) + HOP - 1) // HOP]
    lags = np.arange(int(SR / (440 * 2 ** ((low - 69.55) / 12))) + 2)
    minimum = SR / (440 * 2 ** ((high - 68.45) / 12))
    guesses = []
    for start in range(0, len(frames), 256):
        a = frames[start : start + 256]
        a = a - a.mean(axis=1, keepdims=True)
        corr = fft.irfft(abs(fft.rfft(a, n=size * 2)) ** 2)[:, : len(lags)]
        power = np.pad(np.cumsum(a * a, axis=1), ((0, 0), (1, 0)))
        nsdf = (
            2 * corr / (power[:, size - lags] + power[:, -1:] - power[:, lags] + 1e-8)
        )
        for row in nsdf:
            peaks = signal.find_peaks(row, height=0.60)[0]
            peaks = peaks[peaks >= minimum - 0.5]
            if not len(peaks):
                guesses.append((-1, 0))
                continue
            k = peaks[row[peaks] >= row[peaks].max() * 0.91][0]
            left, m, right = row[k - 1 : k + 2]
            lag = k + 0.5 * (left - right) / (left - 2 * m + right + 1e-10)
            guesses.append((round(69 + 12 * np.log2(SR / (440 * lag))), m))
    return np.array(guesses).T


def melody(scores, attacks):
    """Staying on the same string vibration costs nothing. A clear attack
    makes switching cheap. An overtone needs several frames of evidence."""
    count, width = scores.shape
    best = scores[0].copy()
    parent = np.zeros((count, width), dtype=np.int16)
    choices = np.arange(width)
    evidence = ndimage.maximum_filter1d(attacks, size=5, axis=0)
    for i in range(1, count):
        winner = best.argmax()
        change = best[winner] - np.clip(3.5 - 4 * evidence[i], 0.6, 3)
        parent[i] = np.where(change > best, winner, choices)
        best = np.maximum(best, change) + scores[i]
    path = np.empty(count, dtype=int)
    path[-1] = best.argmax()
    for i in range(count - 1, 0, -1):
        path[i - 1] = parent[i, path[i]]
    return path


def detect(x, tuning):
    low, high = min(tuning), max(tuning) + FRETS
    frames, attacks = predictions(x)
    pitches = np.arange(low, high + 1)
    n = len(frames)
    # Combine independent evidence before choosing one pitch per time slice.
    estimate, confidence = periodicity(x, low, high)
    matches = pitches[None, :] == estimate[:, None]
    scores = frames[:, pitches - 21] + matches * confidence[:, None] * 0.64
    rms = np.sqrt(
        np.mean(np.pad(x, (0, n * HOP - len(x))).reshape(-1, HOP) ** 2, axis=1)
    )
    level = ndimage.maximum_filter1d(rms, 3)
    # Infer a path for each sounding region. Gaps reset the pitch prior.
    active = (scores.max(axis=1) >= 0.39) & (level >= max(0.001, np.max(level) * 0.018))
    track = np.full(n, -1, dtype=int)
    for (region,) in ndimage.find_objects(ndimage.label(active)[0]):
        track[region] = pitches[
            melody(scores[region], attacks[region, low - 21 : high - 20])
        ]
    # Detect a second pick on a ringing string even when the pitch never changes.
    prior = np.pad(ndimage.uniform_filter1d(rms, 3), (3, 0))[:n]
    rise = level / (prior + 0.004)
    repicks = signal.find_peaks(rise, distance=7, height=1.85)[0]
    cuts = set(np.flatnonzero(np.diff(track)) + 1)
    for i in repicks:
        if i < 6 or i + 5 >= n or track[i] < 0:
            continue
        if not np.all(track[i - 5 : i + 5] == track[i]):
            continue
        onset = attacks[i - 3 : i + 4, track[i] - 21].max()
        if onset > 0.3 or rise[i] > 3:
            cuts.add(int(i))
    notes = []
    boundaries = [0, *sorted(cuts), n]
    for a, b in zip(boundaries, boundaries[1:]):
        if track[a] < 0 or b - a < 5:
            continue
        # A brief uncertain transition can split a sustained note.
        pitch = int(track[a])
        start, end = (
            round(int(a) * HOP / SR, 4),
            round(min(int(b) * HOP, len(x)) / SR, 4),
        )
        if (
            notes
            and notes[-1]["pitch"] == pitch
            and 0 < start - notes[-1]["end"] < 0.052
            and rise[a:b].max() < 1.8
        ):
            notes[-1]["end"] = end
        else:
            notes.append(dict(start=start, end=end, pitch=pitch))
    return notes


def positions(pitch, tuning):
    return [
        (s, pitch - base) for s, base in enumerate(tuning) if 0 <= pitch - base <= FRETS
    ]


def finger(notes, tuning, position=2):
    """Shortest path through candidate strings, with a configurable hand position."""
    if not notes:
        return []
    costs = {}
    parents = []
    for i, note in enumerate(notes):
        links, updated = {}, {}
        for s, fret in positions(note["pitch"], tuning):
            base = abs((fret or 2) - position) * 0.32
            if not costs:
                updated[s] = base
                continue

            def move(prev):
                last = notes[i - 1]["pitch"] - tuning[prev]
                gap = note["start"] - notes[i - 1]["end"]
                reach = abs(fret - last) if fret and last else 0
                travel = max(0, reach - 3) * 1.75 + reach * 0.18 + abs(s - prev) * 0.64
                return costs[prev] + travel * (0.15 if gap > 0.35 else 1)

            links[s] = min(costs, key=move)
            updated[s] = base + move(links[s])
        if not updated:
            raise ValueError("Pitch outside this instrument’s range.")
        costs = updated
        parents.append(links)
    s = min(costs, key=costs.get)
    result = []
    for i in reversed(range(len(notes))):
        result.append(dict(notes[i], string=s, fret=notes[i]["pitch"] - tuning[s]))
        if i:
            s = parents[i][s]
    return result[::-1]


def example(tuning):
    """An original, deterministic plucked-string phrase, fed through the same detector."""
    root = 45 if len(tuning) == 6 else 33
    out = np.zeros(int(SR * 8.6), dtype="float32")
    rng = np.random.default_rng(9)
    for i, offset in enumerate(
        [0, 7, 12, 15, 14, 12, 7, 7, 0, 5, 10, 14, 12, 10, 7, 0]
    ):
        hz = 440 * 2 ** ((root + offset - 69) / 12)
        t = (
            np.arange(int(SR * (0.87 if i == 15 else (0.39, 0.29, 0.43, 0.39)[i % 4])))
            / SR
        )
        tone = sum(
            np.sin(2 * np.pi * t * k * hz)
            * np.exp(-t * (2 + k * 0.85))
            * np.sin(0.73 * k)
            / k
            for k in range(1, 10)
        )
        tone += 0.055 * rng.standard_normal(len(t)) * np.exp(-120 * t)
        start = int((0.18 + i * 0.49 + (0.0, 0.014, -0.006, 0.018)[i % 4]) * SR)
        tone *= (0.94, 0.61, 0.78, 0.66, 0.82, 0.54, 0.75, 0.52)[i % 8]
        out[start : start + len(t)] += (
            tone * np.minimum(1, 250 * t) * np.minimum(1, (t[-1] - t) * 60)
        )
    return out
