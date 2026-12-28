import os
import tempfile

# Never use (or download) the real embedding model in tests: search by meaning is tested with a small stand-in.
os.environ["UNIHARNESS_MODELS"] = tempfile.mkdtemp(prefix="uh-models-")


def note_of(call: dict) -> str:
    """The app's context note in one model call: it travels with the learner's newest message."""
    notes = [b["text"] for m in call["messages"] if m["role"] == "user" for b in m["content"] if str(b.get("text", "")).startswith("<app_context>")]
    assert len(notes) == 1  # the newest message has one, older ones don't keep theirs
    return notes[0]
