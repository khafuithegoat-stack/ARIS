"""Voice calls, on this PC only: Parakeet writes down what you say, Kokoro reads ARIS's answer aloud.

Nothing is downloaded until the owner presses the call button. After that one download (about 635 MB) it all works
offline. Models live in tools/voice, the speech library (sherpa-onnx) in tools/voicelib, so ARIS itself stays
standard library only."""
import array
import base64
import gc
import hashlib
import io
import os
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
LIBRARY = "2.0.4"
LIBRARY_BYTES = 21_200_000  # the two Windows wheels, for the progress bar
MODELS = [  # (folder, where it is, bytes, sha256)
    ("kokoro-int8-multi-lang-v1_0", "tts-models/kokoro-int8-multi-lang-v1_0.tar.bz2", 132371493,
     "986f8279096a8feeba7debbb229c9d878cb52caed46ad53279b2a0557bf121d7"),
    ("sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8", "asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8.tar.bz2", 482423982,
     "32138e576b4f074155bb3c51f3a7c242c741948b5fce2c6e670cfbf43ccd4775"),
]
VOICES = {"af_heart": 3, "am_michael": 16, "bf_emma": 21, "bm_george": 26}  # Kokoro v1.0 speaker numbers
THREADS = max(2, min(4, (os.cpu_count() or 4) // 2))
HEARING = max(2, min(6, (os.cpu_count() or 4) // 2))  # nothing else is busy while you talk


class Voice:
    def __init__(self, root):
        self.models = Path(root) / "tools" / "voice"
        self.lib = Path(root) / "tools" / "voicelib"
        self.lock = threading.Lock()  # one piece of speech work at a time
        self.job, self.error, self.done_bytes, self.step = None, "", 0, ""
        self.tts, self.tts_accent, self.stt, self.used = None, "", None, 0.0

    # ------------------------------------------------------------------ setting up
    def ready(self):
        return (self.lib / ".done").is_file() and all((self.models / name / ".done").is_file() for name, *_ in MODELS)

    def status(self):
        total = LIBRARY_BYTES + sum(m[2] for m in MODELS)
        busy = bool(self.job and self.job.is_alive())
        state = "ready" if self.ready() else "downloading" if busy else "error" if self.error else "missing"
        return {"state": state, "step": self.step, "error": self.error, "mb": round(total / 1e6),
                "percent": min(99, int(self.done_bytes * 100 / total)) if busy else 100 if state == "ready" else 0}

    def setup(self):
        """Starts the download in the background. Safe to call again: it carries on where it stopped."""
        if self.ready() or (self.job and self.job.is_alive()):
            return self.status()
        self.error, self.done_bytes, self.step = "", 0, "Starting"
        self.job = threading.Thread(target=self._setup, daemon=True)
        self.job.start()
        return self.status()

    def _setup(self):
        try:
            self.models.mkdir(parents=True, exist_ok=True)
            self._library()
            self.done_bytes = LIBRARY_BYTES
            for name, path, size, sha in MODELS:
                self._model(name, path, size, sha)
            self.step = ""
        except Exception as e:
            self.error = str(e) or "the download didn't finish"

    def _library(self):
        if (self.lib / ".done").is_file():
            return
        self.step = "Getting the speech library"
        exe = sys.executable
        if exe.lower().endswith("pythonw.exe"):
            exe = exe[:-len("pythonw.exe")] + "python.exe"
        r = subprocess.run([exe, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--upgrade", "--no-deps",
                            "--only-binary", ":all:", "--target", str(self.lib), f"sherpa-onnx=={LIBRARY}", f"sherpa-onnx-core=={LIBRARY}"],
                           capture_output=True, text=True, timeout=1200, creationflags=0x08000000 if os.name == "nt" else 0)
        if r.returncode:
            raise RuntimeError("couldn't install the speech library: " + (r.stderr.strip().splitlines() or ["pip failed"])[-1][:200])
        (self.lib / ".done").write_text(LIBRARY, encoding="utf-8")

    def _model(self, name, path, size, sha):
        folder = self.models / name
        if (folder / ".done").is_file():
            self.done_bytes += size
            return
        self.step = "Downloading the voice" if "kokoro" in name else "Downloading the listener"
        part = self.models / (name + ".tar.bz2.part")
        self._download(RELEASES + path, part, size)
        h = hashlib.sha256()
        with open(part, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        if h.hexdigest() != sha:
            part.unlink()
            raise RuntimeError("a download arrived damaged. Try again.")
        self.step = "Unpacking"
        unpack(part, self.models)
        (folder / ".done").write_text(sha, encoding="utf-8")
        part.unlink()

    def _download(self, url, part, size):
        """Resumes a half-finished file, so a dropped connection doesn't spend the data twice."""
        before, stalls, had, why = self.done_bytes, 0, -1, ""
        while True:  # gives up after six tries with nothing new, not six in all: this is a big file on a slow line
            have = part.stat().st_size if part.is_file() else 0
            stalls, had = (0 if have > had else stalls + 1), max(had, have)
            if have == size or stalls >= 6:
                break
            if have > size:
                part.unlink()
                have = 0
            headers = {"User-Agent": "ARIS/1.0"}
            if have:
                headers["Range"] = f"bytes={have}-"
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                    if have and r.status != 206:
                        have = 0
                    with open(part, "ab" if have else "wb") as f:
                        while True:
                            block = r.read(1 << 18)
                            if not block:
                                break
                            f.write(block)
                            have += len(block)
                            self.done_bytes = before + have
            except (urllib.error.URLError, OSError) as e:
                why = f"the connection dropped ({e}). "
                time.sleep(3)
        if not part.is_file() or part.stat().st_size != size:
            raise RuntimeError(f"{why or 'the download did not finish. '}Press the call button to carry on.")
        self.done_bytes = before + size

    # ------------------------------------------------------------------ speaking and hearing
    def _library_loaded(self):
        if not self.ready():
            raise RuntimeError("Voice isn't set up yet.")
        if str(self.lib) not in sys.path:
            sys.path.insert(0, str(self.lib))
        import sherpa_onnx
        return sherpa_onnx

    def _speaker(self, accent):
        self.used = time.monotonic()
        if self.tts is None or self.tts_accent != accent:
            so, m = self._library_loaded(), self.models / MODELS[0][0]
            lexicon = f"{m / ('lexicon-gb-en.txt' if accent == 'b' else 'lexicon-us-en.txt')},{m / 'lexicon-zh.txt'}"
            self.tts = None
            self.tts = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(kokoro=so.OfflineTtsKokoroModelConfig(
                model=str(m / "model.int8.onnx"), voices=str(m / "voices.bin"), tokens=str(m / "tokens.txt"),
                data_dir=str(m / "espeak-ng-data"), dict_dir=str(m / "dict"), lexicon=lexicon), num_threads=THREADS),
                max_num_sentences=1))
            self.tts_accent = accent
        return self.tts

    def _listener(self):
        self.used = time.monotonic()
        if self.stt is None:
            so, m = self._library_loaded(), self.models / MODELS[1][0]
            self.stt = so.OfflineRecognizer.from_transducer(
                encoder=str(m / "encoder.int8.onnx"), decoder=str(m / "decoder.int8.onnx"), joiner=str(m / "joiner.int8.onnx"),
                tokens=str(m / "tokens.txt"), model_type="nemo_transducer", num_threads=HEARING)
        return self.stt

    def warm(self, voice="af_heart"):
        """Loads both models, so the first turn of a call isn't slow."""
        with self.lock:
            self._listener()
            self._speaker(str(voice)[:1])

    def rest(self, seconds):
        """Puts both voice models away when no call has used them for that long. The next call loads them again."""
        if (self.tts or self.stt) and time.monotonic() - self.used > seconds and self.lock.acquire(blocking=False):
            try:
                self.tts = self.stt = None
                gc.collect()
            finally:
                self.lock.release()

    def hear(self, pcm):
        """pcm: base64 of 16 kHz mono 16-bit sound. Returns the words."""
        raw = base64.b64decode(pcm)
        if len(raw) > 16000 * 2 * 45:
            raise ValueError("That was too long. Say it in shorter pieces.")
        samples = array.array("h")
        samples.frombytes(raw[:len(raw) // 2 * 2])
        if sys.byteorder == "big":
            samples.byteswap()
        if len(samples) < 3200:  # under a fifth of a second is a click, not speech
            return ""
        with self.lock:
            stt = self._listener()
            stream = stt.create_stream()
            stream.accept_waveform(16000, [x / 32768 for x in samples])
            stt.decode_stream(stream)
            return stream.result.text.strip()

    def say(self, text, voice="af_heart"):
        """A WAV file of `text` in one of the VOICES."""
        text = str(text).strip()[:600]
        if not text:
            raise ValueError("nothing to say")
        voice = voice if voice in VOICES else "af_heart"
        with self.lock:
            audio = self._speaker(voice[:1]).generate(text, sid=VOICES[voice], speed=1.0)
        out = array.array("h", (int(max(-1.0, min(1.0, x)) * 32767) for x in audio.samples))
        if sys.byteorder == "big":
            out.byteswap()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(audio.sample_rate)
            w.writeframes(out.tobytes())
        return buf.getvalue()


def unpack(archive, into):
    """Unpacks a model archive, refusing anything that would land outside `into`."""
    root = Path(into).resolve()
    with tarfile.open(archive, "r:bz2") as tar:
        for member in tar:
            target = (root / member.name).resolve()
            if not (member.isfile() or member.isdir()) or (target != root and root not in target.parents):
                if member.issym() or member.islnk():
                    continue
                raise RuntimeError("the archive has a file in a strange place, so it was not unpacked")
            if hasattr(tarfile, "data_filter"):
                tar.extract(member, root, filter="data")
            else:
                tar.extract(member, root)
