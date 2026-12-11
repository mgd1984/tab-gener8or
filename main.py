"""Run exactly the same detector and fingering logic as the Streamlit app."""

import argparse
from pathlib import Path

from exports import midi, tab
from transcribe import decode, detect, finger, TUNINGS


def main():
    parser = argparse.ArgumentParser(
        description="Transcribe a single guitar or bass line."
    )
    parser.add_argument("recording", type=Path)
    parser.add_argument("--instrument", choices=TUNINGS, default="Guitar")
    parser.add_argument("--position", type=int, choices=(2, 6, 10), default=2)
    args = parser.parse_args()
    tuning = TUNINGS[args.instrument]
    path = args.recording
    try:
        notes = finger(detect(decode(path.read_bytes()), tuning), tuning, args.position)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    if not notes:
        parser.error("No playable notes detected.")
    text = tab(notes, tuning)
    path.with_suffix(".txt").write_text(text, encoding="utf8")
    path.with_suffix(".mid").write_bytes(midi(notes, tuning))
    print(text)


if __name__ == "__main__":
    main()
