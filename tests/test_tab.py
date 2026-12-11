from io import BytesIO
import unittest

import mido
import numpy as np
import soundfile as sf

from exports import edited, midi, tab
from transcribe import SR, TUNINGS, decode, detect, example, finger, positions

GUITAR = TUNINGS["Guitar"]


def recording(x, sr=SR, kind="WAV"):
    buffer = BytesIO()
    sf.write(buffer, x, sr, format=kind)
    return buffer.getvalue()


class TestTab(unittest.TestCase):
    def test_phrase(self):
        for name, tuning in TUNINGS.items():
            with self.subTest(name=name):
                x = decode(recording(example(tuning)))
                detected = detect(x, tuning)
                expected = [
                    45,
                    52,
                    57,
                    60,
                    59,
                    57,
                    52,
                    52,
                    45,
                    50,
                    55,
                    59,
                    57,
                    55,
                    52,
                    45,
                ]
                if name == "Bass":
                    expected = [p - 12 for p in expected]
                self.assertEqual([z["pitch"] for z in detected], expected)
                for i, n in enumerate(detected):
                    self.assertAlmostEqual(n["start"], 0.18 + i * 0.49, delta=0.055)
                    self.assertGreater(n["end"], n["start"])
                for n in finger(detected, tuning):
                    self.assertEqual(n["pitch"], tuning[n["string"]] + n["fret"])
                    self.assertTrue(0 <= n["fret"] <= 22)

    def test_repick_continuous(self):
        t = np.arange(SR) / SR
        x = np.sin(2 * np.pi * 220 * t) * np.exp(-6 * (t % 0.5))
        notes = detect(decode(recording(x)), GUITAR)
        self.assertEqual([n["pitch"] for n in notes], [57, 57])

    def test_stereo_and_formats(self):
        t = np.arange(44100) / 44100
        x = 0.4 * np.sin(2 * np.pi * 329.63 * t)
        for kind in ("WAV", "MP3", "FLAC", "OGG"):
            with self.subTest(kind=kind):
                y = decode(recording(np.column_stack([x, x]), 44100, kind))
                self.assertEqual([n["pitch"] for n in detect(y, GUITAR)], [64])

    def test_invalid_input(self):
        for data in [
            b"bad file",
            recording(np.zeros(SR)),
            recording(np.ones(5)),
            recording(np.zeros(SR * 91)),
        ]:
            with self.assertRaises(ValueError):
                decode(data)

    def test_short_scale_over_window_boundary(self):
        t = np.arange(int(44100 * 0.36)) / 44100
        scale = [52, 55, 59, 64, 0, 64, 60, 57, 52]
        x = np.hstack(
            [
                np.sin(2 * np.pi * t * 440 * 2 ** ((p - 69) / 12))
                * 0.75
                * np.exp(-t * 1.5)
                * np.clip(np.minimum(t, t[-1] - t) * 80, 0, 1)
                if p
                else np.zeros_like(t)
                for p in scale
            ]
        )
        notes = detect(decode(recording(x, 44100)), GUITAR)
        self.assertEqual([n["pitch"] for n in notes], [p for p in scale if p])
        self.assertGreater(notes[4]["start"] - notes[3]["end"], 0.3)
        self.assertLess(notes[-1]["end"], len(x) / 44100 + 0.001)

    def test_positions(self):
        self.assertIn((0, 0), positions(64, GUITAR))
        self.assertIn((1, 5), positions(64, GUITAR))
        self.assertEqual(positions(38, GUITAR), [])
        self.assertEqual(positions(38, TUNINGS["Drop D"]), [(5, 0)])
        melody = [
            dict(start=i * 0.25, end=i * 0.25 + 0.24, pitch=p)
            for i, p in enumerate([64, 66, 67, 66])
        ]
        self.assertNotEqual(finger(melody, GUITAR, 2), finger(melody, GUITAR, 10))

    def test_exports_follow_edits(self):
        source = [
            dict(start=0.2, end=0.5, pitch=64),
            dict(start=0.7, end=0.9, pitch=67),
            dict(start=1.2, end=1.5, pitch=64),
        ]
        notes = finger(source, GUITAR)
        result = edited(notes, [[0, 64, 1], [2, 65, 0]], GUITAR)
        self.assertIn("B|-5", tab(result, GUITAR))
        parsed = mido.MidiFile(file=BytesIO(midi(result, GUITAR)))
        self.assertEqual([m.note for m in parsed if m.type == "note_on"], [64, 65])
        self.assertAlmostEqual(parsed.length, 1.5, places=3)
        for invalid in ([[0, 64, 5]], [[1, 64, 0], [0, 64, 0]], [[999, 64, 0]], None):
            self.assertEqual(edited(notes, invalid, GUITAR), notes)
        self.assertEqual(edited(notes, [], GUITAR), [])


if __name__ == "__main__":
    unittest.main()
