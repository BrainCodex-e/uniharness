"""Listening and speaking on this computer: no key, no cost, and no sound leaves it.

Listening: Whisper (small on the processor for English and Spanish; ivrit.ai's Hebrew model, on the graphics card when it
fits). Speaking: Kokoro for English and Spanish, Piper with Phonikud for Hebrew. A sentence that mixes languages is cut
into pieces and each piece gets the voice of its own language.

The models download once, on request, into the same folder as the search model, and are checked against fixed hashes.
The Hebrew voices and the phonikud-tts package are for non-commercial use.
"""

from __future__ import annotations

import ctypes
import hashlib
import io
import os
import re
import threading
from importlib.util import find_spec
from pathlib import Path

HF = "https://huggingface.co/"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
SMALL = HF + "Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/"
IVRIT = HF + "ivrit-ai/whisper-large-v3-turbo-ct2/resolve/72ad623a37947395efcc3933132353790e5a12f5/"
PIPER = HF + "Phonikud/phonikud-tts-checkpoints/resolve/ff64ba389a3833c49a85c58fc51a7060a6984b87/"
NIKUD = HF + "Phonikud/phonikud-onnx/resolve/b806189fe1fc0085b1012b7560ffb5e8ecfd72a2/"
DICTA = HF + "dicta-il/dictabert-large-char-menaked/resolve/4dfc20b94565d7868e1c8c00bf039d38c071a062/"

# pack -> [(file under the voice folder, address, size, sha256)]
PACKS = {
    "main": [
        ("small/config.json", SMALL + "config.json", 2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
        ("small/model.bin", SMALL + "model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
        ("small/tokenizer.json", SMALL + "tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("small/vocabulary.txt", SMALL + "vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
        ("kokoro.onnx", KOKORO + "kokoro-v1.0.int8.onnx", 92361271, "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb"),
        ("kokoro-voices.bin", KOKORO + "voices-v1.0.bin", 28214398, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
    ],
    "he": [
        ("hebrew/config.json", IVRIT + "config.json", 1405, "c805eff43fc2a1d00d5cfa315e4b2230895f34994257c185959808a116e7c4f0"),
        ("hebrew/model.bin", IVRIT + "model.bin", 1617884968, "db2a2265aa012c16c7db9edda3d699c99f984efdd3f2e22a72a8ce7e9720f3a2"),
        ("hebrew/preprocessor_config.json", IVRIT + "preprocessor_config.json", 357, "654cf18d3e163b948ceaf9766da56ce0b52de265d58673cf61c9376f126bd499"),
        ("hebrew/tokenizer.json", IVRIT + "tokenizer.json", 2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
        ("hebrew/vocabulary.json", IVRIT + "vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
        ("nikud.onnx", NIKUD + "phonikud-1.0.int8.onnx", 307844158, "113afb58d3140502aa1e7691cdc6b240b56cf97e5852fc870e1a7fb5a400dd62"),
        ("nikud-tokenizer.json", DICTA + "tokenizer.json", 18016, "8e62e3b46c924e14fc32c749ef8944c311411ce9c4dc01c5b606953a169140ba"),
        ("piper-a.onnx", PIPER + "shaul.onnx", 63516050, "7bcbd364b0bc357df8ef6c7c873e48f22897df16ec6c9d8f9d7ef792f6ae03c9"),
        ("piper-b.onnx", PIPER + "michael.onnx", 63516050, "d2824d46ecd7ca8a206686d818d3178effe4661ce78bdb4e754eed32fe604320"),
        ("piper.json", PIPER + "model.config.json", 7073, "7f790dce7e26969a535ecda2715cc7da9c5261269cbf11c213d107b611458679"),
    ],
}
NEEDS = {"main": ("faster_whisper", "kokoro_onnx", "soundfile"), "he": ("faster_whisper", "phonikud_tts", "soundfile")}
LANGS = ("en", "es", "he")
RATE = 24000  # what we speak in; Hebrew (22050) is converted
HEAR_RATE = 16000
MAX_SECS = 120  # longest single thing to listen to
VOICES = {"en": {"A": ("af_heart", "en-us"), "B": ("am_michael", "en-us")}, "es": {"A": ("ef_dora", "es"), "B": ("em_alex", "es")}}


class NotReady(RuntimeError):
    pass


# ---------------------------------------------------------------------------- what to say
WORDS = {
    "en": {"=": "equals", "+": "plus", "-": "minus", "*": "times", "/": "over", "^": "to the power of", "2": "squared", "3": "cubed", "sqrt": "the square root of",
           "<": "is less than", ">": "is greater than", "≤": "is at most", "≥": "is at least", "≈": "is about", "→": "gives", "%": "percent", "_": "", "code": "The code is on the screen.",
           "table": "The table is on the screen.", "int": "the integral of", "sum": "the sum of", "inf": "infinity", "≠": "is not equal to", "±": "plus or minus"},
    "es": {"=": "es igual a", "+": "más", "-": "menos", "*": "por", "/": "sobre", "^": "elevado a", "2": "al cuadrado", "3": "al cubo", "sqrt": "la raíz cuadrada de",
           "<": "es menor que", ">": "es mayor que", "≤": "es como mucho", "≥": "es al menos", "≈": "es más o menos", "→": "da", "%": "por ciento", "_": "", "code": "El código está en la pantalla.",
           "table": "La tabla está en la pantalla.", "int": "la integral de", "sum": "la suma de", "inf": "infinito", "≠": "no es igual a", "±": "más o menos"},
    "he": {"=": "שווה", "+": "ועוד", "-": "פחות", "*": "כפול", "/": "חלקי", "^": "בחזקת", "2": "בריבוע", "3": "בשלישית", "sqrt": "שורש של",
           "<": "קטן מ", ">": "גדול מ", "≤": "לכל היותר", "≥": "לפחות", "≈": "בערך", "→": "נותן", "%": "אחוז", "_": "", "code": "הקוד מופיע על המסך.",
           "table": "הטבלה מופיעה על המסך.", "int": "האינטגרל של", "sum": "הסכום של", "inf": "אינסוף", "≠": "לא שווה ל", "±": "פלוס מינוס"},
}
SIGNS = {r"\times": "*", r"\cdot": "*", r"\div": "/", r"\leq": "≤", r"\le": "≤", r"\geq": "≥", r"\ge": "≥", r"\approx": "≈", r"\to": "→", r"\rightarrow": "→", r"\neq": "≠",
         r"\ne": "≠", r"\pm": "±", "−": "-", "·": "*", "×": "*", "÷": "/"}


def math_words(tex: str, lang: str) -> str:
    """A short formula as someone would read it out. Long ones only come close; they're on the screen anyway."""
    w, t = WORDS[lang], tex
    t = re.sub(r"\\(?:text|mathrm|mathbf|operatorname|mathit)\{([^{}]*)\}", r" \1 ", t)
    t = re.sub(r"\\(left|right|displaystyle|quad|qquad|,|;|!|:)", " ", t)
    for _ in range(4):  # innermost first
        t = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r" \1 / \2 ", t)
        t = re.sub(r"\\sqrt\{([^{}]*)\}", lambda m: f" {w['sqrt']} {m[1]} ", t)
        t = re.sub(r"\^\{([^{}]*)\}", lambda m: f"^{m[1].strip()} " if len(m[1].strip()) < 2 else f" {w['^']} {m[1]} ", t)
        t = re.sub(r"_\{([^{}]*)\}", r" \1 ", t)
    for a, b in SIGNS.items():
        t = re.sub(re.escape(a) + (r"(?![A-Za-z])" if a[0] == "\\" else ""), f" {b} ", t)
    t = t.replace(r"\int", f" {w['int']} ").replace(r"\sum", f" {w['sum']} ").replace(r"\infty", f" {w['inf']} ").replace(r"\%", "%")
    t = re.sub(r"\^\s*([23])(?!\d)", lambda m: f" {w[m[1]]} ", t)
    t = t.replace("^", f" {w['^']} ").replace("_", " ")
    t = re.sub(r"\\([A-Za-z]+)", r" \1 ", t)
    t = re.sub(r"[{}\\&]", " ", t)
    t = re.sub(r"[=+\-*/<>≤≥≈→%≠±]", lambda m: f" {w[m[0]]} ", t)
    return re.sub(r"\s+", " ", t).strip()


def speakable(md: str, lang: str = "en") -> str:
    """The tutor's Markdown as text to say: no symbols, no links, no page references; formulas as words."""
    lang, w = (lang if lang in WORDS else "en"), WORDS.get(lang, WORDS["en"])
    t = re.sub(r"```.*?(```|\Z)", f"\n{w['code']}\n", md, flags=re.S)
    t = re.sub(r"(?:^[ \t]*\|.*\|[ \t]*(?:\n|\Z))+", f"\n{w['table']}\n", t, flags=re.M)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"\([^()\n]*\.(?:pdf|pptx?|docx?|md|txt)[^()\n]*\)", "", t, flags=re.I)  # (lecture5.pdf p.12)
    t = re.sub(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\\((.+?)\\\)|(?<![\\\w])\$([^$\n]+?)\$(?!\d)", lambda m: " " + math_words(next(g for g in m.groups() if g), lang) + " ", t, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"^\s{0,3}(?:#{1,6}|>|[-*+]|\d+[.)])\s+", "", t, flags=re.M)
    t = re.sub(r"\*\*|__|~~|(?<!\w)[*_]|[*_](?!\w)", "", t)
    t = re.sub(r"<[^>\n]{1,40}>", " ", t)
    t = re.sub("[\U0001F000-\U0001FAFF\u2190-\u21ff\u2300-\u23ff\u2600-\u27bf\u2b00-\u2bff\ufe0f\u200d]", " ", t.replace("→", ", "))
    lines = [x.strip() for x in t.splitlines() if x.strip()]
    lines = [x if re.search(r"[.!?:;,…]$", x) else x + "." for x in lines]
    return re.sub(r"[ \t]+", " ", " ".join(lines)).strip()


HEB = re.compile(r"[\u0590-\u05FF]")
ES_MARK = re.compile(r"[¿¡ñáéíóúü]", re.I)
ES_WORDS = set("el la los las un una unos unas de del que y en por para con es son está están estoy soy eres quiero quisiera puedo tiene tengo hola gracias favor buenos "
               "buenas días tardes noches dónde cómo cuánto cuesta qué me te se le mi tu su al muy más pero cuenta mesa agua café yo usted ustedes hay donde como".split())
EN_WORDS = set("the a an is are was were you your i we they it this that of to and in on for with how what where when why do does did can could would means say said not or if as at be".split())


def _latin(text: str, prefer: str) -> str:
    """English or Spanish, for a piece in Latin letters."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    es = sum(x in ES_WORDS for x in words) + 2 * bool(ES_MARK.search(text))
    en = sum(x in EN_WORDS for x in words)
    return "es" if es > en else "en" if en > es else (prefer if prefer in ("en", "es") else "en")


def pieces(text: str, prefer: str = "en") -> list[tuple[str, str]]:
    """Cut text into (language, words) so each language is said by its own voice."""
    out: list[tuple[str, str]] = []
    # sentences, and inside them quoted words: in a Spanish lesson the explanation is English and the examples aren't
    for part in re.findall(r"[\"“”«»][^\"“”«»]+[\"“”«»]|(?:[^\"“”«».!?…]|[.](?=\S))+[.!?…]*|[\"“”«»]", text):
        if not re.search(r"\w", part):
            continue
        if HEB.search(part):
            for run in re.findall(r"[A-Za-z\u00C0-\u024F][A-Za-z\u00C0-\u024F0-9'\- ]*|[^A-Za-z\u00C0-\u024F]+", part):
                if re.search(r"\w", run):
                    out.append(("he" if HEB.search(run) or not re.search(r"[A-Za-z]", run) else _latin(run, prefer), run.strip()))
        else:
            out.append((_latin(part, prefer), part.strip()))
    joined: list[tuple[str, str]] = []
    for lang, t in out:
        if joined and joined[-1][0] == lang and len(joined[-1][1]) + len(t) < 300:
            joined[-1] = (lang, joined[-1][1] + " " + t)
        else:
            joined.append((lang, t))
    return joined


# ---------------------------------------------------------------------------- the models
class Voice:
    def __init__(self, folder: Path | None = None):
        root = os.environ.get("UNIHARNESS_MODELS") or Path.home() / ".cache" / "uniharness" / "models"
        self.dir = folder or Path(root) / "voice"
        self._m: dict = {}
        self._load, self._hear, self._say = threading.RLock(), threading.Lock(), threading.Lock()
        self.job: dict = {}  # the running download: {pack, mb, total} or {pack, error}

    def missing_packages(self) -> list[str]:
        return [p for p in dict.fromkeys(NEEDS["main"] + NEEDS["he"]) if not find_spec(p)]

    def ready(self, pack: str) -> bool:
        return all(find_spec(p) for p in NEEDS[pack]) and all((self.dir / f[0]).is_file() for f in PACKS[pack])

    def status(self) -> dict:
        return {"installed": not self.missing_packages(), "ready": {p: self.ready(p) for p in PACKS},
                "mb": {p: sum(f[2] for f in fs if not (self.dir / f[0]).is_file()) // 1_000_000 for p, fs in PACKS.items()}, "job": self.job}

    def languages(self) -> list[str]:
        return (["en", "es"] if self.ready("main") else []) + (["he"] if self.ready("he") else [])

    def download(self, pack: str) -> None:
        import httpx

        todo = [f for f in PACKS[pack] if not (self.dir / f[0]).is_file()]
        self.job = {"pack": pack, "mb": 0, "total": sum(f[2] for f in todo) // 1_000_000}
        done = 0
        try:
            for name, url, _, sha in todo:
                dst = self.dir / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                tmp, h = dst.with_name(dst.name + ".part"), hashlib.sha256()
                with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
                    r.raise_for_status()
                    with tmp.open("wb") as f:
                        for part in r.iter_bytes(1 << 20):
                            f.write(part)
                            h.update(part)
                            done += len(part)
                            self.job["mb"] = done // 1_000_000
                if h.hexdigest() != sha:
                    tmp.unlink()
                    raise RuntimeError("The download was damaged or changed, so I threw it away. Try again.")
                os.replace(tmp, dst)
            self.job = {}
        except Exception as e:
            self.job = {"pack": pack, "error": str(e) or type(e).__name__}

    def start_download(self, pack: str) -> None:
        with self._load:
            if self.job and not self.job.get("error"):
                return
            self.job = {"pack": pack, "mb": 0, "total": 0}
        threading.Thread(target=self.download, args=(pack,), daemon=True).start()

    # ---- loading, once each
    def _get(self, key: str, make):
        with self._load:
            if key not in self._m:
                self._m[key] = make()
            return self._m[key]

    def _whisper(self, lang: str):
        pack, folder = ("he", "hebrew") if lang == "he" else ("main", "small")
        if not self.ready(pack):
            raise NotReady(pack)

        def make():
            from faster_whisper import WhisperModel

            threads = max(1, min(4, (os.cpu_count() or 2) // 2))
            if lang == "he" and _cuda():
                try:
                    import numpy as np

                    m = WhisperModel(str(self.dir / folder), device="cuda", compute_type="int8")
                    list(m.transcribe(np.zeros(HEAR_RATE, dtype="float32"), language="he", beam_size=1)[0])  # a missing driver file only shows now
                    return m
                except Exception as e:
                    print(f"Hebrew listening can't use the graphics card ({e}); using the processor.")
            return WhisperModel(str(self.dir / folder), device="cpu", compute_type="int8", cpu_threads=threads)

        return self._get("hear-" + folder, make)

    def _kokoro(self):
        def make():
            from kokoro_onnx import Kokoro

            return Kokoro(str(self.dir / "kokoro.onnx"), str(self.dir / "kokoro-voices.bin"))

        return self._get("kokoro", make)

    def _piper(self, who: str):
        from phonikud_tts import Phonikud, Piper

        def nikud():
            import phonikud_onnx.model as pm
            from tokenizers import Tokenizer

            here = str(self.dir / "nikud-tokenizer.json")
            pm.Tokenizer = type("LocalTokenizer", (), {"from_pretrained": staticmethod(lambda name: Tokenizer.from_file(here))})  # it would ask the Hub every time
            return Phonikud(str(self.dir / "nikud.onnx"))

        return (self._get("nikud", nikud),
                self._get("piper" + who, lambda: Piper(str(self.dir / f"piper-{who.lower()}.onnx"), str(self.dir / "piper.json"))))

    def warm(self, lang: str) -> None:
        """Load what a talk in this language needs, so the first answer isn't the slow one."""
        try:
            self._whisper(lang)
            self.say({"en": "Okay.", "es": "Vale.", "he": "בסדר."}[lang], lang)
        except Exception:
            pass

    # ---- the two things it does
    def hear(self, audio, lang: str) -> str:
        """Speech (mono float32 at 16 kHz) to text. Silence and noise give an empty string."""
        import numpy as np

        audio = np.asarray(audio, dtype="float32")[: MAX_SECS * HEAR_RATE]
        if len(audio) < HEAR_RATE // 5 or float(np.abs(audio).max()) < 0.005:
            return ""
        model = self._whisper(lang)
        with self._hear:
            segs, _ = model.transcribe(audio, language=lang, beam_size=1, condition_on_previous_text=False)
            keep = [s.text.strip() for s in segs if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8)]
        return " ".join(x for x in keep if x).strip()

    def say(self, text: str, lang: str = "en", who: str = "A", slow: bool = False):
        """Text to speech (mono float32 at RATE)."""
        import numpy as np

        have, out = self.languages(), []
        for piece_lang, words in pieces(text, lang):
            if piece_lang not in have:
                continue
            out += [self._say_piece(words, piece_lang, who, slow), np.zeros(int(RATE * 0.12), dtype="float32")]
        if not out:
            if text.strip() and not have:
                raise NotReady("main")
            return np.zeros(0, dtype="float32")
        return np.concatenate(out)

    def _say_piece(self, words: str, lang: str, who: str, slow: bool):
        import numpy as np

        if lang == "he":
            from phonikud_tts import phonemize

            nikud, piper = self._piper(who)
            with self._say:
                a, sr = piper.create(phonemize(nikud.add_diacritics(words)), is_phonemes=True, **({"length_scale": 1.5} if slow else {}))
            if sr != RATE:
                n = round(len(a) * RATE / sr)
                a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a)
        else:
            name, code = VOICES[lang][who]
            with self._say:
                a, _ = self._kokoro().create(words, voice=name, lang=code, speed=0.7 if slow else 1.0)
        a = np.asarray(a, dtype="float32")
        return a * (0.8 / peak) if len(a) and (peak := float(np.abs(a).max())) > 0 else a  # the voices are recorded at different levels


def _cuda() -> bool:
    """Is there a graphics card Whisper can use? Its libraries come as Python packages, so they're loaded by path."""
    try:
        import ctranslate2

        if not ctranslate2.get_cuda_device_count():
            return False
        for pkg in ("cublas", "cudnn"):
            spec = find_spec("nvidia")
            for base in (spec.submodule_search_locations if spec else []):
                for so in sorted(Path(base, pkg, "lib").glob("*.so*")):
                    try:
                        ctypes.CDLL(str(so), mode=ctypes.RTLD_GLOBAL)
                    except OSError:
                        pass
        return True
    except Exception:
        return False


def pcm16(data: bytes):
    """What the browser sends: raw 16-bit mono samples at 16 kHz."""
    import numpy as np

    return np.frombuffer(data[: len(data) // 2 * 2], dtype="<i2").astype("float32") / 32768


def as_file(audio, fmt: str = "WAV") -> bytes:
    import soundfile as sf

    b = io.BytesIO()
    sf.write(b, audio, RATE, format=fmt)
    return b.getvalue()


VOICE = Voice()
