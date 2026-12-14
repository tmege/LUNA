"""Hands-free voice: listens for the wake word, transcribes and speaks, all on this machine.

Nothing is recorded: speech that does not start with the wake word is transcribed in memory, then forgotten.
"""
import contextlib
import difflib
import os
import queue
import re
import subprocess
import threading
import time
import unicodedata
from pathlib import Path

VOICES = Path(__file__).resolve().parent / "voices"
EARS = "nemo-parakeet-tdt-0.6b-v3"  # runs on the processor: the GPU is busy with the language model
RATE = 16000
FRAME = 512  # 32 ms, imposed by the speech detector
# What the recognizer writes when someone says "Pabby", which is not a real word ("Papy" must stay out).
VARIANTS = {"pabby": "pabby paby pabi pabie pabbi pabbie baby babi babie babby babbie fabi faby fabby fabie "
                     "pabri pabli pabis pabbys abby abbie".split()}
CALLS = {"hey", "he", "eh", "et", "ey", "ok", "okay", "dis", "dit", "di", "bonjour", "salut", "bon", "allo", "ah", "oh", "a"}


class VoiceError(Exception):
    pass


# ---------- Words ----------

CYRILLIC = str.maketrans("пабисто", "pabisto")  # the recognizer sometimes switches alphabet on short words


def plain(text):
    text = text.lower().translate(CYRILLIC)
    text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", text).split()


def is_wake(word, wake):
    known = VARIANTS.get(wake)
    if known:
        return word in known
    return word == wake or (len(wake) > 4 and difflib.SequenceMatcher(None, word, wake).ratio() >= 0.8)


def after_wake(text, wake):
    """Request that follows the wake word, '' when it stands alone, None when it is absent."""
    wake = "".join(plain(wake))
    words = list(re.finditer(r"[^\W_]+(?:['’-][^\W_]+)*", text))
    for i, m in enumerate(words[:3]):
        word = "".join(plain(m[0]))
        glued = [word[len(c):] for c in ("hey", "he", "ey", "e", "et", "dis", "dit") if word.startswith(c)]
        if is_wake(word, wake) or any(is_wake(g, wake) for g in glued):
            rest = text[m.end():].lstrip(" ,.!?;:…-")
            return rest[:1].upper() + rest[1:]
        if word not in CALLS:
            return None
    return None


def is_echo(heard, spoken):
    """True when the microphone only picked up pab7's own voice."""
    heard, spoken = plain(heard), set(plain(spoken))
    return bool(heard) and sum(w in spoken for w in heard) >= 0.7 * len(heard)


def to_speech(text):
    """Markdown to something pleasant to hear."""
    text = re.sub(r"```.*?(```|$)", " Le code est à l'écran. ", text, flags=re.S)
    text = re.sub(r"(?m)^\s*\|.*\|\s*$\n?", "", text)  # tables stay on screen
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "un lien", text)
    text = re.sub(r"(?m)^\s*(#+|[-*•]|>)\s+", "", text)
    text = re.sub(r"[*_`~]", "", text)
    text = re.sub(r"(?<=\d)[   ](?=\d{3}(?!\d))", "", text)  # 12 500 -> 12500
    text = re.sub(r"(\d+),(\d\d)\s*€", r"\1 euros \2", text)
    text = re.sub(r"\s*€", " euros", text)
    text = re.sub(r"\bPAB7\b", "Pabby", text, flags=re.I)
    text = "".join(c for c in text if unicodedata.category(c) not in ("So", "Sk", "Cs", "Co", "Cn"))  # emojis
    return re.sub(r"\s+", " ", text).strip()


def sentences(text):
    """Splits a growing text: (complete sentences, rest)."""
    if text.count("```") % 2:
        cut = text.rfind("```")
        return sentences(text[:cut])[0], text[cut:]
    ends = [m.end() for m in re.finditer(r"[.!?…:](?=\s)\s+|\n+", text)]
    return (text[:ends[-1]], text[ends[-1]:]) if ends else ("", text)


# ---------- Mouth ----------

class Mouth:
    """Speaks sentences one after the other, in the background."""

    def __init__(self, name):
        path = VOICES / f"{name}.onnx"
        if not path.exists():
            raise VoiceError(f"Voice not found: {name}. Run: pab7 --setup-voice")
        from piper_tts import PiperVoice
        self.voice = PiperVoice.load(path)
        self.todo, self.buffer = queue.Queue(), ""
        self.spoken, self.ended = "", 0.0
        self.silenced, self.talking = threading.Event(), False
        threading.Thread(target=self.work, daemon=True).start()

    def feed(self, piece):
        done, self.buffer = sentences(self.buffer + piece)
        self.say(done)

    def flush(self):
        rest, self.buffer = self.buffer, ""
        self.say(rest)

    def say(self, text):
        text = to_speech(text)
        if re.search(r"\w", text) and not self.silenced.is_set():
            self.spoken = (self.spoken + " " + text)[-1500:]
            self.talking = True
            self.todo.put(text)

    def stop(self):
        """Silent until the next start()."""
        self.silenced.set()
        self.buffer = ""

    def start(self):
        self.wait()
        self.silenced.clear()
        self.spoken = ""

    def wait(self, give_up=lambda: False):
        while self.talking and not give_up():
            time.sleep(0.03)

    def work(self):
        import sounddevice as sd
        while True:
            text = self.todo.get()
            with contextlib.suppress(Exception):  # a speaker problem must not end the conversation
                if not self.silenced.is_set():
                    for chunk in self.voice.synthesize(text):
                        with sd.OutputStream(samplerate=chunk.sample_rate, channels=1, dtype="int16") as out:
                            samples = chunk.audio_int16_array.reshape(-1, 1)
                            for i in range(0, len(samples), 2048):
                                if self.silenced.is_set():
                                    break
                                out.write(samples[i:i + 2048])
            if self.todo.empty():
                self.ended = time.time()
                self.talking = False


# ---------- Ears ----------

class Heard:
    def __init__(self, text, start, end):
        self.text, self.start, self.end = text, start, end


def load_ears():
    import onnx_asr
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 4
    return onnx_asr.load_model(EARS, quantization="int8", sess_options=options, providers=["CPUExecutionProvider"])


class Ears:
    """Cuts what the microphone hears into sentences and transcribes them, in the background."""

    def __init__(self, source=None, silence=0.7):
        self.source, self.silence = source, silence
        self.heard, self.frames = queue.Queue(), queue.Queue()
        self.ready, self.closed, self.hearing = threading.Event(), threading.Event(), False
        self.error, self.level = None, 0.0
        self.thread = threading.Thread(target=self.work, daemon=True)
        self.thread.start()

    def work(self):
        stream = None
        try:
            os.environ["HF_HUB_OFFLINE"] = "1"  # the model is already here: no network access
            import numpy as np
            from silero_vad_lite import SileroVAD
            model = load_ears()

            def transcribe(samples):
                return model.recognize(samples, sample_rate=RATE).strip()
            transcribe(np.zeros(RATE, np.float32))
            detector = SileroVAD(RATE)
            if self.source is None:
                import sounddevice as sd
                stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=FRAME,
                                        callback=lambda data, *_: self.frames.put((time.time(), data[:, 0].copy())))
                stream.start()
            else:
                threading.Thread(target=lambda: [self.frames.put(f) for f in self.source], daemon=True).start()
            self.ready.set()
            self.listen(np, detector, transcribe)
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            self.ready.set()
        finally:
            if stream:
                with contextlib.suppress(Exception):
                    stream.close()

    def listen(self, np, detector, transcribe):
        before, speech, quiet, voiced, start = [], [], 0.0, 0, 0.0
        step = FRAME / RATE
        while not self.closed.is_set():
            try:
                stamp, frame = self.frames.get(timeout=0.2)
            except queue.Empty:
                continue
            self.level = max(self.level * 0.999, float(np.abs(frame).max()))
            talking = detector.process(memoryview(np.ascontiguousarray(frame, np.float32))) > (0.35 if speech else 0.5)
            if not speech:
                before = (before + [frame])[-12:]  # keeps the very beginning of the word
                voiced = voiced + 1 if talking else 0
                if voiced >= 2:
                    speech, quiet, start = before, 0.0, stamp
                    before, self.hearing = [], True
                continue
            speech.append(frame)
            voiced += talking
            quiet = 0.0 if talking else quiet + step
            if quiet >= self.silence or len(speech) * step > 25:
                if voiced * step >= 0.2:
                    text = transcribe(np.concatenate(speech))
                    if re.search(r"\w", text):
                        self.heard.put(Heard(text, start, stamp))
                speech, voiced, self.hearing = [], 0, False

    def close(self):
        self.closed.set()
        self.thread.join(timeout=3)


# ---------- Conversation ----------

class Conversation:
    """Decides which sentences are for pab7."""
    FOLLOW_UP = 7  # seconds during which the wake word is not needed after an answer

    def __init__(self, ears, mouth, wake):
        self.ears, self.mouth, self.wake = ears, mouth, wake
        self.open_until = 0.0

    def request(self, heard):
        """Text addressed to pab7, '' when it was only called, None when it is not for pab7."""
        during = self.mouth.talking or heard.start < self.mouth.ended + 0.3
        if during and is_echo(heard.text, self.mouth.spoken):
            return None
        rest = after_wake(heard.text, self.wake)
        if rest is None and not during and heard.start < self.open_until:
            return heard.text
        return rest

    def next(self, timeout=0.1):
        """Waits a moment for a sentence. Returns the same values as request()."""
        try:
            return self.request(self.ears.heard.get(timeout=timeout))
        except queue.Empty:
            return None

    def stay_open(self, seconds=FOLLOW_UP):
        self.open_until = time.time() + seconds


STOP = re.compile(r"^(stop|arrete|arrete toi|tais toi|silence|annule|c est bon|chut)( merci)?$")
LEAVE = re.compile(r"^(au revoir|bonne nuit|quitte le mode vocal|desactive le micro|coupe le micro|arrete d ecouter)\b")


def is_order(text, pattern):
    return bool(pattern.match(" ".join(plain(text))))


def chime(name="Tink"):
    subprocess.Popen(["/usr/bin/afplay", f"/System/Library/Sounds/{name}.aiff"], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def setup(voice):
    """Downloads the models once. The only step that uses the network."""
    import sys
    print("Speech recognition (about 700 MB)…")
    load_ears()
    VOICES.mkdir(exist_ok=True)
    if not (VOICES / f"{voice}.onnx").exists():
        print(f"Voice {voice}…")
        subprocess.run([sys.executable, "-m", "piper_tts.download_voices", "--download-dir", str(VOICES), voice], check=True)
    print("Voice is ready. Start pab7 and type /voice")
