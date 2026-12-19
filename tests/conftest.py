import os
import tempfile

# Never use (or download) the real embedding model in tests: search by meaning is tested with a small stand-in.
os.environ["UNIHARNESS_MODELS"] = tempfile.mkdtemp(prefix="uh-models-")
