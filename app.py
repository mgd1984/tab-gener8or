import base64
import hashlib
from io import BytesIO
from pathlib import Path

import numpy as np
import soundfile as sf
import streamlit as st
import streamlit.components.v1 as components

from exports import edited, midi, tab
from transcribe import MAX_SECONDS, SR, TUNINGS, decode, detect, example, finger

st.set_page_config(
    page_title="Tab Gener8or", layout="wide", initial_sidebar_state="collapsed"
)
player = components.declare_component(
    "tab_player", path=str(Path(__file__).parent / "player")
)

folio = st.context.is_embedded and st.query_params.get("view") == "folio"
if folio:
    assets = Path(__file__).parent
    st.html("<style>" + (assets / "folio.css").read_text() + "</style>")
    components.html((assets / "folio.html").read_text(), height=0)
else:
    st.markdown(
        """
<style>
.stMainBlockContainer {max-width: 1060px; padding: 3.4rem 4% 2.5rem;}
[data-testid="stHeader"] {background: transparent; height: 2rem;}
[data-testid="stToolbar"] {top: .4rem;}
h1 {font: 400 clamp(2.4rem,6vw,3.8rem)/1.08 "Iowan Old Style",Palatino,Georgia,serif!important;
    letter-spacing:-.046em!important; padding:0!important;}
[data-testid=stCaptionContainer] p {font-size:.89rem; color:#acaeaf;}
[data-testid=stBaseButton-segmented_controlActive] {background:#28251f;color:#ead19a;}
[data-testid=stDownloadButton] button {width:100%;}
[data-testid=stHorizontalBlock] {gap:1rem;}
@media(max-width:640px){.stMainBlockContainer{padding-top:2.8rem;}
[data-testid=stHorizontalBlock] {gap:.45rem;}}
</style>""",
        unsafe_allow_html=True,
    )


def player_args(audio):
    buf = BytesIO()
    sf.write(buf, audio, SR, format="WAV", subtype="PCM_16")
    padded = np.pad(abs(audio), (0, -len(audio) % 500))
    peaks = padded.reshape(500, -1).max(axis=1)
    return {
        "wav": base64.b64encode(buf.getvalue()).decode(),
        "duration": len(audio) / SR,
        "peaks": (peaks / max(peaks.max(), 1e-6)).round(3).tolist(),
    }


def run():
    if not folio:
        st.title("Tab Gener8or", anchor=False)
        st.caption("Transcribe a solo guitar or bass line, one note at a time.")
    source, instrument, register = st.columns([1.45, 1, 1])
    mode = source.segmented_control(
        "Recording",
        ["Example", "File", "Mic"],
        default="Example",
        selection_mode="single",
    )
    tuning = TUNINGS[instrument.selectbox("Instrument", list(TUNINGS))]
    center = register.selectbox(
        "Hand position",
        [2, 6, 10],
        format_func={2: "Open", 6: "5th fret", 10: "9th fret"}.get,
    )
    if not mode:
        st.info("Choose an example, a file or the microphone.")
        return
    if mode == "Example":
        key = "example-" + str(len(tuning))
        name = "example"
    else:
        st.caption(
            f"Up to {MAX_SECONDS} seconds · 24 MB. This Streamlit server processes your audio in memory."
        )
        source_file = (
            st.audio_input("Record a phrase")
            if mode == "Mic"
            else st.file_uploader(
                "Choose a recording", type=["wav", "mp3", "flac", "ogg"]
            )
        )
        if not source_file:
            return
        data = source_file.getvalue()
        key = hashlib.sha256(data).hexdigest()
        name = Path(source_file.name).stem

    # Per-session only. Rerendering edits and downloads never reruns inference.
    analysis = st.session_state.get("analysis")
    if not analysis or analysis["key"] != (key, tuning):
        with st.spinner("Listening for notes…"):
            try:
                x = example(tuning) if mode == "Example" else decode(data)
                notes = detect(x, tuning)
            except ValueError as err:
                st.error(str(err))
                return
        analysis = dict(key=(key, tuning), notes=notes, **player_args(x))
        st.session_state.analysis = analysis
    if not analysis["notes"]:
        st.info(
            "No clear notes in this instrument’s range. Try a louder single line or check the tuning."
        )
        return
    original = finger(analysis["notes"], tuning, center)
    edits = player(
        wav=analysis["wav"],
        duration=analysis["duration"],
        peaks=analysis["peaks"],
        notes=original,
        tuning=tuning,
        folio=folio,
        sample=mode == "Example",
        score_id=f"{key}-{tuning}-{center}",
        key=f"score-{key}-{tuning}-{center}",
        default=None,
    )
    result = edited(original, edits, tuning)
    if result != original:
        st.caption(
            f"Edited tab · {len(result)} notes. MIDI keeps the pitch and timing. The text file also keeps your fingering."
        )
    a, b = st.columns(2)
    a.download_button(
        "Download tab · TXT",
        tab(result, tuning),
        f"{name}.txt",
        mime="text/plain",
        disabled=not result,
        on_click="ignore",
        width="stretch",
    )
    b.download_button(
        "Download MIDI",
        midi(result, tuning),
        f"{name}.mid",
        mime="audio/midi",
        disabled=not result,
        on_click="ignore",
        width="stretch",
    )
    if not folio or result != original:
        st.caption(
            "Changing the recording, instrument or hand position starts a fresh tab. Download your edits first."
        )
    with st.expander("How the notes land on the strings"):
        st.write(
            "Spotify’s Basic Pitch estimates which notes are sounding. A second pitch check measures the vibration in the recording. The app follows one line and looks for fresh attacks, including repeated notes."
        )
        st.write(
            "For each pitch, it tries every string up to fret 22 and chooses a path through the phrase that keeps stretches and string changes small. Your hand position shifts the balance. Use the string buttons to overrule it."
        )
        st.write(
            "The built-in example is a synthesized plucked string. Chords, bends, long echoes and backing tracks can confuse the detector. Tab spacing is approximate. MIDI preserves the measured timing."
        )


run()
