# Tab Gener8or

Play a single guitar or bass line, listen to the transcription and adjust the fingering. The app runs on Streamlit. The example is synthesized on demand and passes through the same detector as an uploaded recording.

## Run locally

Use Python 3.11. From the project directory run

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
.venv/bin/python -m unittest discover -s tests
```

The Streamlit entry point is `app.py`. For an iframe, append `?embed=true` to the app URL. Microphone capture requires browser permission and a secure origin or localhost. Uploads and microphone audio go to the Streamlit server. The app holds the most recent analysis in the session and writes no recordings to disk.

The CLI runs the same transcription and creates sibling .txt and .mid files.

```sh
.venv/bin/python main.py phrase.wav --instrument Guitar --position 2
```

## Playing and editing

- WAV, MP3, FLAC or Ogg, up to 24 MB and 90 seconds, one or two channels. Use an isolated line and leave some space between notes.
- Choose standard six-string guitar, drop D or standard four-string bass. The hand position is a preference. Changing a setting generates a fresh tab.
- Compare the source and the tab at the same point. Select a fret number to play from that note. Lowercase e is the high E. Move a note between strings without changing its pitch, adjust by semitones or remove it. Undo steps through the last 64 changes.
- Text spacing approximates the rhythm. Standard MIDI uses detected times and pitches. MIDI does not encode the selected string.
- Chords, very short notes, bends, interference from other instruments and room echo can produce wrong notes. The detector follows a single pitch at a time.

## Implementation

The ONNX weights in `model/nmp.onnx` are the unmodified ICASSP 2022 model from [Spotify Basic Pitch](https://github.com/spotify/basic-pitch), release 0.4.0. Its Apache 2.0 license and notices are included alongside it. Inference runs on CPU, with no model download. A waveform periodicity check complements the note activations. Attack detection separates repeated plucks. A shortest-path search prefers compact fingerings across a phrase. The custom Streamlit component handles playback and note edits. Streamlit validates edits and prepares the two downloads.
