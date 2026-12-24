"""Hands-free voice: listens for the wake word, transcribes and speaks, all on this machine.

Nothing is recorded: speech that does not start with the wake word is transcribed in memory, then forgotten.
"""
import contextlib
import difflib
import fcntl
import importlib.util
import os
import queue
import re
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

VOICES = Path(__file__).resolve().parent.parent / "voices"
EARS = "nemo-parakeet-tdt-0.6b-v3"  # runs on the processor: the GPU is busy with the language model
RATE = 16000
FRAME = 512  # 32 ms, imposed by the speech detector
# What the recognizer writes when someone says the wake word.
VARIANTS = {"luna": "luna louna loona lunar lula lunna lumina".split()}
# How it writes "hey", depending on the language it believes it hears.
HEY = "hey he eh ey hei hay hee".split()
CALLS = {"hi", "hello", "yo", "hey", "he", "eh", "et", "ey", "ok", "okay", "dis", "dit", "di", "d", "bonjour", "salut", "bon", "allo", "ah", "oh", "a"}


# What Luna says by itself, in the language of the conversation (English when it is missing here).
PHRASES = {
    "en": {"code": "The code is on the screen.", "link": "a link", "permission": "I need your permission on the screen.",
           "unchecked": "Careful, one amount is not verified. Look at the screen."},
    "fr": {"code": "Le code est à l'écran.", "link": "un lien", "permission": "J'ai besoin de ton accord à l'écran.",
           "unchecked": "Attention, un montant n'est pas vérifié. Regarde l'écran."},
}


def phrase(key, lang):
    return PHRASES.get(lang, PHRASES["en"])[key]


class VoiceError(Exception):
    pass


def installed(voices):
    """Whether the packages and the voices are there. Checked without loading them."""
    return all(importlib.util.find_spec(m) for m in ("onnx_asr", "piper_tts", "sounddevice")) and all((VOICES / f"{n}.onnx").exists() for n in voices.values())


LOCK = Path(__file__).resolve().parent.parent / "memory" / "voice.lock"
lock = None


def alone():
    """Only one window listens at a time: otherwise they would all answer."""
    global lock
    if lock is None:
        LOCK.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        f = open(LOCK, "w")
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        lock = f  # released by the system when Luna closes, even after a crash
    return True


def leave():
    global lock
    if lock:
        lock.close()
        lock = None


# ---------- Words ----------

CYRILLIC = str.maketrans("пабистолун", "pabistolun")  # the recognizer sometimes switches alphabet on short words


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
    """Request that follows the wake words, '' when they stand alone, None when they are absent."""
    *call, wake = plain(wake) or [""]  # "hey luna": the name alone is not enough
    words = list(re.finditer(r"[^\W_]+(?:['’-][^\W_]+)*", text))
    for i, m in enumerate(words[:3]):
        word = "".join(plain(m[0]))
        glued = [word[len(c):] for c in ("hey", "he", "ey", "e", *(() if call else ("et", "dis", "dit", "di"))) if word.startswith(c)]
        called = not call or (i and "".join(plain(words[i - 1][0])) in (HEY if call == ["hey"] else call))
        if (called and is_wake(word, wake)) or any(is_wake(g, wake) for g in glued):
            rest = text[m.end():].lstrip(" ,.!?;:…-")
            return rest[:1].upper() + rest[1:]
        if word not in CALLS:
            return None
    return None


def is_echo(heard, spoken):
    """True when the microphone only picked up Luna's own voice."""
    heard, spoken = plain(heard), set(plain(spoken))
    return bool(heard) and sum(w in spoken for w in heard) >= 0.7 * len(heard)


# Frequent words that tell languages apart.
COMMON = {lang: set(words.split()) for lang, words in {
    "en": "the is are was were i you it he she they we my your his her this that what when where who how why which and of to in "
          "on for with from have has do does can will would not there here yes hello thanks please time day good night morning it's i'm "
          "don't tell give make show read write",
    "fr": "le la les un une des du de et est sont était je tu il elle nous vous ils mon ma mes ton ta tes son sa ses ce cette "
          "que qui quoi quand où comment pourquoi quel quelle dans sur pour avec sans pas ne plus oui non bonjour merci heure "
          "jour nuit bonne bon fait font c'est j'ai as ai au aux en y",
    "es": "el la los las un una unos y es son era yo tú él ella nosotros mi tu su este esta que qué quién cuándo dónde cómo por "
          "para con sin no sí hola gracias hora día en de del al muy está están hay",
    "de": "der die das ein eine einen und ist sind war ich du er sie es wir ihr mein dein sein dieser diese was wer wann wo wie "
          "warum in auf für mit ohne nicht ja nein hallo danke uhr tag zu von im am den dem",
    "it": "il lo la gli le un una e è sono era io tu lui lei noi mio tuo suo questo questa che chi quando dove come perché in su "
          "per con senza non sì no ciao grazie ora giorno di del della al sei ha ho",
    "pt": "o a os as um uma e é são era eu você ele ela nós meu seu este esta que quem quando onde como por para com sem não "
          "sim olá obrigado hora dia em de do da no na está"}.items()}


NAMES = {"en": "English", "fr": "French", "es": "Spanish", "de": "German", "it": "Italian", "pt": "Portuguese"}


def language(text, default):
    """Language of a text, or the default when nothing points to one."""
    words = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", text.lower().replace("’", "'"))
    words += [part for w in words if "'" in w for part in w.split("'")]
    scores = {lang: sum(w in common for w in words) for lang, common in COMMON.items()}
    best = max(scores.values())
    return default if not best or scores.get(default) == best else max(scores, key=scores.get)


def to_speech(text, lang="en"):
    """Markdown to something pleasant to hear."""
    text = re.sub(r"```.*?(```|$)", f" {phrase('code', lang)} ", text, flags=re.S)
    text = re.sub(r"(?m)^\s*\|.*\|\s*$\n?", "", text)  # tables stay on screen
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", phrase("link", lang), text)
    text = re.sub(r"(?m)^\s*(#+|[-*•]|>)\s+", "", text)
    text = re.sub(r"[*_`~]", "", text)
    text = re.sub(r"(?<=\d)[   ](?=\d{3}(?!\d))", "", text)  # 12 500 -> 12500
    text = re.sub(r"(\d+),(\d\d)\s*€", r"\1 euros \2", text)
    text = re.sub(r"\s*€", " euros", text)
    if lang == "fr":
        text = re.sub(r"\bLuna\b", "Louna", text, flags=re.I)  # otherwise said with a French u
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

    def __init__(self, names):
        from piper_tts import PiperVoice
        self.voices = {}
        for lang, name in names.items():
            path = VOICES / f"{name}.onnx"
            if not path.exists():
                raise VoiceError(f"Voice not found: {name}. Run: luna --setup-voice")
            self.voices[lang] = PiperVoice.load(path)
        self.lang = next(iter(self.voices))  # language of the conversation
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
        self.lang = language(text, self.lang)
        text = to_speech(text, self.lang)
        if re.search(r"\w", text) and not self.silenced.is_set():
            self.spoken = (self.spoken + " " + text)[-1500:]
            self.talking = True
            self.todo.put((self.voices.get(self.lang) or next(iter(self.voices.values())), text))

    def tell(self, key):
        self.say(phrase(key, self.lang))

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
            voice, text = self.todo.get()
            with contextlib.suppress(Exception):  # a speaker problem must not end the conversation
                if not self.silenced.is_set():
                    for chunk in voice.synthesize(text):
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


class Detector:
    """Tells whether someone is speaking: the Silero model, 32 ms at a time."""
    def __init__(self):
        import numpy as np
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        self.np = np
        self.model = ort.InferenceSession(str(Path(__file__).resolve().parent.parent / "assets" / "silero_vad.onnx"), options, providers=["CPUExecutionProvider"])
        self.state, self.context = np.zeros((2, 1, 128), np.float32), np.zeros((1, 64), np.float32)

    def process(self, samples):
        np = self.np
        heard = np.concatenate([self.context, np.asarray(samples, np.float32).reshape(1, -1)], axis=1)
        out, self.state = self.model.run(None, {"input": heard, "state": self.state, "sr": np.array(RATE, np.int64)})
        self.context = heard[:, -64:]  # the model expects the end of the previous piece
        return float(out[0, 0])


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
            model = load_ears()

            def transcribe(samples):
                return model.recognize(samples, sample_rate=RATE).strip()
            transcribe(np.zeros(RATE, np.float32))
            detector = Detector()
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
            talking = detector.process(frame) > (0.35 if speech else 0.5)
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
    """Decides which sentences are for Luna."""
    FOLLOW_UP = 7  # seconds during which the wake word is not needed after an answer

    def __init__(self, ears, mouth, wake):
        self.ears, self.mouth, self.wake = ears, mouth, wake
        self.open_until = 0.0

    def request(self, heard):
        """Text addressed to Luna, '' when it was only called, None when it is not for Luna."""
        during = self.mouth.talking or heard.start < self.mouth.ended + 0.3
        if during and is_echo(heard.text, self.mouth.spoken):
            return None
        rest = after_wake(heard.text, self.wake)
        if rest is None and (order := after_wake(heard.text, self.wake.split()[-1])) and is_order(order, STOP):
            return order  # "Luna, stop" is enough to interrupt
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


# English and French, whatever the voice.
STOP = re.compile(r"^(stop|stop talking|be quiet|shut up|quiet|cancel|that s enough|arrete|arrete toi|tais toi|silence|annule|c est bon|chut)( merci| thanks| thank you)?$")
LEAVE = re.compile(r"^(goodbye|good bye|good night|leave voice mode|(turn|switch) off the mic(rophone)?|stop listening|"
                   r"au revoir|bonne nuit|quitte le mode vocal|desactive le micro|coupe le micro|arrete d ecouter)\b")


def is_order(text, pattern):
    words = plain(text)
    # The name may come first, misheard: "Lumina, good night".
    return any(pattern.match(" ".join(w)) for w in (words, words[1:] if len(words) <= 5 else []))


def chime(name="Tink"):
    if sys.platform != "darwin":  # no system sounds to rely on: a short note
        import numpy as np
        import sounddevice as sd
        t = np.linspace(0, 0.12, 2880, endpoint=False)
        with contextlib.suppress(Exception):  # a missing sound must not end the conversation
            sd.play((0.2 * np.sin(2 * np.pi * (880 if name == "Tink" else 587) * t) * np.exp(-t * 25)).astype("float32"), 24000)
        return
    subprocess.Popen(["/usr/bin/afplay", f"/System/Library/Sounds/{name}.aiff"], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def setup(voices):
    """Downloads the models once. The only step that uses the network."""
    # The default accelerated download can hang forever when the connection drops: use plain HTTP, with a time limit.
    os.environ.update(HF_HUB_DISABLE_XET="1", HF_HUB_DOWNLOAD_TIMEOUT="30")
    print("Speech recognition (about 700 MB)…", flush=True)
    for attempt in range(1, 6):
        try:
            load_ears()
            break
        except ImportError:
            raise
        except Exception as e:  # network errors come from several libraries
            if attempt == 5:
                raise VoiceError(f"Download failed: {str(e)[:300]}") from e
            print(f"Connection problem, resuming ({attempt}/4)…", flush=True)
            time.sleep(5 * attempt)
    VOICES.mkdir(exist_ok=True)
    for name in voices.values():
        if not (VOICES / f"{name}.onnx").exists():
            print(f"Voice {name}…")
            subprocess.run([sys.executable, "-m", "piper_tts.download_voices", "--download-dir", str(VOICES), name], check=True)
    print("Voice is ready. Start Luna, then say her name")
