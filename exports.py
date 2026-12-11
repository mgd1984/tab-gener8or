"""Keep the text, playback and MIDI representations of a performance in sync."""

from io import BytesIO
import mido
from transcribe import positions


def edited(original, changes, tuning):
    if not isinstance(changes, list) or len(changes) > len(original):
        return original
    result = []
    previous = -1
    for item in changes:
        if (
            not isinstance(item, list)
            or len(item) != 3
            or not all(isinstance(i, int) and not isinstance(i, bool) for i in item)
        ):
            return original
        idx, pitch, string = item
        if not previous < idx < len(original) or not 0 <= string < len(tuning):
            return original
        fret = pitch - tuning[string]
        if (string, fret) not in positions(pitch, tuning):
            return original
        result.append(dict(original[idx], pitch=pitch, string=string, fret=fret))
        previous = idx
    return result


def midi(notes, tuning):
    result = mido.MidiFile(type=0, ticks_per_beat=480)
    track = result.add_track()
    track.append(mido.MetaMessage("set_tempo", tempo=500000))
    track.append(mido.Message("program_change", program=33 if len(tuning) == 4 else 25))
    cursor = 0
    for note in notes:
        begin, end = round(note["start"] * 960), round(note["end"] * 960)
        track.append(
            mido.Message(
                "note_on", note=note["pitch"], velocity=88, time=begin - cursor
            )
        )
        track.append(
            mido.Message("note_off", note=note["pitch"], velocity=0, time=end - begin)
        )
        cursor = end
    buf = BytesIO()
    result.save(file=buf)
    return buf.getvalue()


def tab(notes, tuning):
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    lines = ["Tab Gener8or", "High string first. Spacing follows the recording.", ""]
    for start in range(0, len(notes), 16):
        chunk = notes[start : start + 16]
        rows = [("e" if p == 64 else names[p % 12]) + "|-" for p in tuning]
        lines.append(f'{chunk[0]["start"]:.2f}s')
        for i, note in enumerate(chunk):
            gap = chunk[i + 1]["start"] - note["start"] if i + 1 < len(chunk) else 0.35
            width = max(3, min(10, round(gap * 9)))
            for s in range(len(tuning)):
                rows[s] += (str(note["fret"]) if s == note["string"] else "").ljust(
                    width, "-"
                )
        lines.extend(row + "|" for row in rows)
        lines.append("")
    return "\n".join(lines)
