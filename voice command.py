import os  # load 'os' (lets us set an environment setting before anything else loads)
os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")  # fix: lets the old Kinova library work even when a newer protobuf is installed
import collections  # load Python's 'collections' toolbox
import collections.abc  # load the newer part of that toolbox
collections.MutableMapping = collections.abc.MutableMapping  # old fix: the Kinova library looks for these names in the old place, so we copy them there
collections.MutableSequence = collections.abc.MutableSequence  # same fix for another name
collections.Sequence = collections.abc.Sequence  # same fix for another name
collections.Iterable = collections.abc.Iterable  # same fix for another name
collections.Mapping = collections.abc.Mapping  # same fix for another name

import sys  # load 'sys' (talks to Python itself)
import os  # load 'os' (works with files and folders)
import time  # load 'time' (clocks and waiting)
import threading  # load 'threading' (do several things at once)
import re  # load 're' (find patterns in text)
import math  # load 'math' (maths stuff like exp)
import json  # load 'json' (read/write data in JSON text format)
import queue  # load 'queue' (a waiting line for jobs)
import difflib  # load 'difflib' (measures how similar two words are)
import tkinter as tk  # load tkinter, the thing that draws the window
from tkinter import ttk, messagebox, scrolledtext  # load extra window parts: nicer buttons, pop-up messages, scrolling text box
import pyttsx3  # load the text-to-speech engine (lets the robot talk)
import speech_recognition as sr  # load speech recognition (mic + Google speech-to-text)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))  # also look for Python files one folder up
import utilities  # load utilities.py (helps connect to the robot)

from kortex_api.autogen.client_stubs.BaseClientRpc import BaseClient  # load the Kinova tool for sending commands to the robot
from kortex_api.autogen.client_stubs.BaseCyclicClientRpc import BaseCyclicClient  # load the Kinova tool for fast low-level robot data
from kortex_api.autogen.messages import Base_pb2  # load the Kinova message types (the 'words' the robot understands)

TIMEOUT_DURATION = 80  # max seconds to wait for a robot move to finish
SPEED = 300.0  # a speed value (not really used)

engine = pyttsx3.init()  # start the text-to-speech voice
engine.setProperty('rate', 180)  # talking speed of the robot voice
engine.setProperty('volume', 1.0)  # volume of the robot voice (1.0 = max)

recognizer = sr.Recognizer()  # make the speech recognizer
speech_lock = threading.Lock()  # a lock so only one thing talks at a time

# What the robot said recently, so the voice filter can ignore its own voice
# coming back through the microphone. Each item: [text, start_time, end_time].
recent_speech = collections.deque(maxlen=12)  # remembers the last 12 things the robot said (to ignore its own echo)
speaking_now = threading.Event()  # a flag that is ON while the robot is talking

_speech_queue = queue.Queue()  # a waiting line of sentences for the robot to say


def _make_windows_voice():  # FIX: pyttsx3 goes silent after the 1st sentence when used in the background
    try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
        import pythoncom, win32com.client  # Windows tools to talk to the built-in Windows voice (SAPI)
        pythoncom.CoInitialize()  # required before using Windows voice in a background thread
        voice = win32com.client.Dispatch("SAPI.SpVoice")  # the Windows voice itself
        voice.Rate = 1  # talking speed (about the same as before)
        voice.Volume = 100  # max volume
        return voice  # give back the working voice
    except Exception as e:  # Windows voice not available?
        print(f"Windows voice not available, using pyttsx3: {e}")  # say why
        return None  # fall back to the old pyttsx3 voice


def _speech_worker():  # background worker that does the actual talking
    """Speaks queued sentences one by one, in the background."""  # short description of this function
    windows_voice = _make_windows_voice()  # the reliable Windows voice (or None)
    while True:  # repeat forever
        entry = _speech_queue.get()  # wait for the next sentence in line
        try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
            with speech_lock:  # make sure nobody else is talking
                entry[1] = time.time()  # write down when it started talking
                if windows_voice is not None:  # Windows voice works?
                    windows_voice.Speak(entry[0])  # speak it and wait until finished (works every time)
                else:  # no Windows voice
                    engine.say(entry[0])  # give the sentence to the old voice engine
                    engine.runAndWait()  # actually speak it, and wait until finished
        except Exception as e:  # if something crashed, catch the error (call it 'e')
            print(f"Speech error: {e}")  # if talking failed, print why
        finally:  # always do this at the end, error or not:
            entry[2] = time.time()  # write down when it stopped talking
            if _speech_queue.empty():  # nothing left to say?
                speaking_now.clear()  # then turn the 'talking' flag OFF


threading.Thread(target=_speech_worker, daemon=True).start()  # start the talking worker in the background when the program starts


def speak(text):  # function the rest of the code calls to make the robot say something
    """Say something WITHOUT waiting for it to finish, so the robot can start
    moving while it talks (before, every movement waited for the sentence)."""  # (end of the description)
    if not text:  # nothing to say?
        return  # stop here and leave this function
    entry = [str(text), time.time(), float("inf")]  # pack the sentence with its start time (end time unknown yet)
    recent_speech.append(entry)  # remember it for the echo filter
    speaking_now.set()  # turn the 'talking' flag ON
    _speech_queue.put(entry)  # put it in the line for the talking worker (doesn't wait)


def listen_command(timeout=5, phrase_time_limit=5):  # OLD listener from the original code (kept, not used anymore)
    try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
        with sr.Microphone() as source:  # open the microphone
            recognizer.adjust_for_ambient_noise(source, duration=0.3)  # listen to the room noise for 0.3s to set the volume level
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)  # record until you stop talking
            except Exception:  # if something crashed, catch it quietly so the app keeps running
                return ""  # give back empty text (meaning: nothing heard)
    except Exception as e:  # if something crashed, catch the error (call it 'e')
        print(f"Microphone error: {e}")  # print the mic problem
        return ""  # give back empty text (meaning: nothing heard)

    try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
        return recognizer.recognize_google(audio).lower()  # send the audio to Google and get the text back in lowercase
    except Exception:  # if something crashed, catch it quietly so the app keeps running
        return ""  # give back empty text (meaning: nothing heard)


# ===================== WHISPER SPEECH RECOGNITION =====================
# Whisper (OpenAI's speech-recognition model, run offline here with
# faster-whisper) turns your voice into text on this PC. It is told the robot's
# command words in advance, so it spells "retract", "souvenir", "gripper"
# right instead of guessing similar everyday words.
USE_WHISPER = True          # False = Google only (the old way)
WHISPER_MODEL = "base.en"   # "small.en" = more accurate with accents, but ~3x slower
USE_GOOGLE_TOO = True       # also ask Google (needs internet) for extra guesses
recognizer.operation_timeout = 5   # don't hang on Google if the internet is slow

_whisper = {"model": None, "failed": False}  # storage for the Whisper model (loaded later)
_whisper_lock = threading.Lock()  # a lock so Whisper isn't loaded twice at once


def get_whisper():  # function that loads Whisper (only the first time)
    """Load Whisper once (takes a few seconds), then reuse it."""  # short description of this function
    if not USE_WHISPER or _whisper["failed"]:  # Whisper turned off or broken? then don't try
        return None  # give back nothing
    with _whisper_lock:  # only one thread at a time in here
        if _whisper["model"] is None:  # not loaded yet?
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                from faster_whisper import WhisperModel  # load the Whisper library
                _whisper["model"] = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")  # load the Whisper model onto the CPU (int8 = smaller and faster)
            except Exception as e:  # if something crashed, catch the error (call it 'e')
                print(f"Whisper not available, using Google only: {e}")  # couldn't load it -> print why
                _whisper["failed"] = True  # remember it's broken so we don't keep trying
                return None  # give back nothing
    return _whisper["model"]  # give back the loaded model


def whisper_prompt():  # builds the hint sentence for Whisper
    """The command words Whisper should expect."""  # short description of this function
    phrases = [p for c in VOICE_COMMANDS + AUTO_COMMANDS for p in c[2]]  # collect every command phrase (built-in + from the robot)
    return "Robot arm commands: " + ", ".join(phrases) + "."  # make one sentence with all of them, e.g. 'Robot arm commands: home, zero, ...'


def whisper_transcribe(audio):  # turns recorded audio into text using Whisper
    """sr.AudioData -> text, or '' if Whisper isn't available or heard no speech."""  # short description of this function
    model = get_whisper()  # get the Whisper model
    if model is None:  # no model?
        return ""  # give back empty text (meaning: nothing heard)
    import numpy as np  # load numpy (fast number crunching)
    pcm = audio.get_raw_data(convert_rate=16000, convert_width=2)  # get the raw sound as 16kHz, 16-bit (what Whisper wants)
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0  # turn the sound into numbers between -1 and 1
    if len(samples) < 16000 * 0.3:  # shorter than 0.3 seconds? too short to be speech
        return ""  # give back empty text (meaning: nothing heard)
    peak = float(np.abs(samples).max())  # find the loudest point
    if peak > 0.01:  # if there's actually some sound...
        samples = samples * (0.9 / peak)          # make quiet speech louder
    try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
        segments, _ = model.transcribe(  # ask Whisper to write down what was said:
            samples, language="en", beam_size=5, initial_prompt=whisper_prompt(),  # English, try 5 options, and give it the command list as a hint
            condition_on_previous_text=False, vad_filter=True, without_timestamps=True,  # don't use old text as context, cut out silence, no timestamps needed
        )  # end of the list of settings above
        # Skip parts Whisper itself thinks were not speech (stops it inventing words).
        text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6)  # join the pieces into one sentence, skipping parts Whisper thinks were not speech
    except Exception as e:  # if something crashed, catch the error (call it 'e')
        print(f"Whisper error: {e}")  # print the Whisper problem
        return ""  # give back empty text (meaning: nothing heard)
    return text.strip().lower()  # give back the text in lowercase


def google_alternatives(audio):  # asks Google for ALL its guesses, not just the best one
    try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
        result = recognizer.recognize_google(audio, show_all=True)  # send audio to Google, ask for every guess
    except Exception:  # if something crashed, catch it quietly so the app keeps running
        return []  # give back an empty list (nothing found)
    if not isinstance(result, dict):  # Google's answer isn't the expected format?
        return []  # give back an empty list (nothing found)
    return [str(a.get("transcript", "")).strip().lower() for a in result.get("alternative", [])]  # pull out every guess, cleaned up and lowercase


def listen_alternatives(timeout=5, phrase_time_limit=5):  # slower listener: record one sentence, then ask Whisper (and Google)
    """Record one sentence and return every guess of what was said, best first:
    Whisper's answer, then Google's. The filter picks the one that is really
    a robot command."""  # (end of the description)
    try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
        with sr.Microphone() as source:  # open the microphone
            recognizer.adjust_for_ambient_noise(source, duration=0.3)  # listen to the room noise for 0.3s first
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)  # record until you stop talking
            except Exception:  # if something crashed, catch it quietly so the app keeps running
                return []  # give back an empty list (nothing found)
    except Exception as e:  # if something crashed, catch the error (call it 'e')
        print(f"Microphone error: {e}")  # print the mic problem
        return []  # give back an empty list (nothing found)

    guesses = []  # empty list of guesses
    w = whisper_transcribe(audio)  # ask Whisper what was said
    if w:  # Whisper heard something?
        guesses.append(w)  # add it as the first guess
    if USE_GOOGLE_TOO or not guesses:  # Google allowed, or Whisper heard nothing?
        guesses += google_alternatives(audio)  # add Google's guesses too
    alts = []  # list without duplicates
    for text in guesses:  # go through every guess
        if text and text not in alts:  # not empty and not already in the list?
            alts.append(text)  # add it
    return alts[:5]  # give back max 5 guesses, best first


# ===================== FAST LISTENER (Vosk, always on) =====================
# How Alexa-style voice control is fast: the microphone stays open all the time
# and a small offline recognizer (Vosk) that ONLY knows the robot's words
# listens continuously. It knows you finished talking after a short pause and
# answers instantly. "stop" is acted on the moment it's heard, mid-sentence.
# Whisper is only asked for a second opinion when Vosk is unsure.
USE_FAST_LISTENER = True     # False = old way (listen, then Whisper/Google)
END_OF_SPEECH_SECS = 0.35    # this much silence = you finished the command
VOSK_CONFIDENT = 0.80        # Vosk at least this sure -> no Whisper needed
WAKE_WORD = None             # e.g. "robot": then only "robot, close grip" counts
VOSK_MODEL_DIRS = [  # places to look for the Vosk speech model:
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "vosk-model-small-en-us-0.15"),  # first: a folder next to this script
    r"C:\Users\lenov\Downloads\Claude Voice\vosk-model-small-en-us-0.15",  # second: the folder from the Claude Voice project
]  # end of the list
NUMBER_WORDS = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four",  # digits to words, because Vosk only knows words ('1' -> 'one')
                "5": "five", "6": "six", "7": "seven", "8": "eight", "9": "nine"}  # the rest of the digits


class FastListener:  # the always-on fast listener (Alexa-style)
    """Always-on microphone + Vosk. Each finished sentence is put in .utterances
    as (text, confidence 0-1, raw audio). Calls on_stop() the instant it hears stop."""  # (end of the description)

    RATE = 16000  # sound quality: 16000 samples per second
    BLOCK = 800                  # 0.05 s of audio per chunk

    def __init__(self, on_stop=None, log=print):  # set up the listener
        self.on_stop = on_stop  # what to call when 'stop' is heard
        self.log = log  # where to write log messages
        self.utterances = queue.Queue()  # line of finished sentences waiting to be handled
        self.model = None  # Vosk model (loaded later)
        self.rec = None  # the recognizer (made later)
        self.rec_lock = threading.Lock()  # lock so two threads don't use the recognizer at once
        self.stream = None  # the microphone stream (opened later)
        self.running = False  # not running yet

    def available(self):  # checks if Vosk + the model are installed
        try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
            import vosk, sounddevice  # noqa: F401
        except Exception:  # if something crashed, catch it quietly so the app keeps running
            return False  # stop and answer 'no / it failed'
        return any(os.path.isdir(d) for d in VOSK_MODEL_DIRS)  # true if any of the model folders exists

    def start(self, words):  # turn the listener on
        import vosk  # load Vosk
        import sounddevice as sd  # load sounddevice (for the microphone)
        vosk.SetLogLevel(-1)  # make Vosk stop printing messages
        if self.model is None:  # model not loaded yet?
            path = next(d for d in VOSK_MODEL_DIRS if os.path.isdir(d))  # find the first model folder that exists
            self.model = vosk.Model(path)  # load the Vosk model from it
        self.set_words(words)  # teach it which words to listen for
        self.audio = queue.Queue()  # line for incoming mic audio
        self.running = True  # mark as running
        self.stream = sd.RawInputStream(samplerate=self.RATE, blocksize=self.BLOCK, dtype="int16",  # open the mic: 16kHz, small chunks, 16-bit...
                                        channels=1, callback=lambda d, f, t, s: self.audio.put(bytes(d)))  # ...1 channel, and put every chunk of sound in the line
        self.stream.start()  # start the microphone
        threading.Thread(target=self._loop, daemon=True).start()  # start the listening loop in the background

    def stop(self):  # turn the listener off
        self.running = False  # mark as not running (the loop will stop)
        try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
            if self.stream:  # is the mic open?
                self.stream.stop()  # stop the mic
                self.stream.close()  # close the mic
        except Exception:  # if something crashed, catch it quietly so the app keeps running
            pass  # do nothing (just ignore it)
        self.stream = None  # forget the mic

    def set_words(self, words):  # sets the list of words Vosk is allowed to hear
        """Only these words can be recognised -> far fewer mistakes."""  # short description of this function
        import vosk  # load Vosk
        vocab = set()  # empty set of words (no duplicates)
        for w in words:  # for every phrase...
            for part in split_numbers(w).split():  # ...split it into words (and split numbers off)
                vocab.add(NUMBER_WORDS.get(part, part))  # add the word, turning digits into words
        grammar = json.dumps(sorted(vocab) + ["[unk]"])  # make the word list in Vosk's format, plus '[unk]' for unknown words
        rec = vosk.KaldiRecognizer(self.model, self.RATE, grammar)  # make a recognizer that only knows those words
        rec.SetWords(True)  # ask it to also give a confidence score per word
        with self.rec_lock:  # lock the recognizer so two threads don't use it at the same time
            self.rec = rec  # swap in the new recognizer

    def flush(self):  # throws away everything heard so far
        """Throw away audio heard so far (e.g. the robot's own voice)."""  # short description of this function
        with self.rec_lock:  # lock the recognizer so two threads don't use it at the same time
            self.rec.Reset()  # clear the recognizer, start fresh
        while not self.audio.empty():  # while there's audio waiting...
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                self.audio.get_nowait()  # ...throw it away
            except queue.Empty:  # the queue was empty (nothing waiting)
                break  # jump out of the loop
        while not self.utterances.empty():  # while there are sentences waiting...
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                self.utterances.get_nowait()  # ...throw them away
            except queue.Empty:  # the queue was empty (nothing waiting)
                break  # jump out of the loop

    @staticmethod  # this function doesn't need 'self' (it doesn't use the window's data)
    def _level(chunk):  # measures how loud a chunk of sound is
        import numpy as np  # load numpy
        x = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)  # turn the sound bytes into numbers
        return float(np.sqrt(np.mean(x * x))) if len(x) else 0.0  # average loudness (RMS); 0 if empty

    @staticmethod  # this function doesn't need 'self' (it doesn't use the window's data)
    def _parse(raw):  # reads Vosk's answer
        r = json.loads(raw)  # turn Vosk's JSON text into a Python dict
        words = [w for w in r.get("result", []) if w.get("word") != "[unk]"]  # keep only real words, not '[unk]'
        text = " ".join(w["word"] for w in words) or r.get("text", "").replace("[unk]", "").strip()  # join the words into a sentence
        conf = sum(w.get("conf", 0) for w in words) / len(words) if words else 0.0  # average confidence of the words (0 to 1)
        return text.strip(), conf  # give back the sentence and the confidence

    def _finish(self, raw, pcm):  # called when a sentence is finished
        text, conf = self._parse(raw)  # get the text and confidence
        if text or len(pcm) > self.RATE * 2 * 0.4:      # words, or 0.4 s+ of unknown speech
            self.utterances.put((text, conf, pcm))  # put (text, confidence, audio) in the line for the voice loop

    def _loop(self):  # the main listening loop (runs forever in the background)
        pcm = bytearray()  # audio of the current sentence
        quiet_since = None  # forget when the silence started
        noise_floor = 300.0  # guess of how loud the background noise is
        stop_fired = False  # did we already fire 'stop' in this sentence?
        while self.running:  # keep going while the listener is on
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                chunk = self.audio.get(timeout=0.2)  # get the next 0.05s of mic audio (wait max 0.2s)
            except queue.Empty:  # the queue was empty (nothing waiting)
                continue  # skip the rest and go to the next round of the loop
            if speaking_now.is_set():  # is the robot talking right now?
                # The robot is talking: don't treat its voice as a command,
                # but still listen for "stop" (unless the robot itself said stop).
                with self.rec_lock:  # lock the recognizer so two threads don't use it at the same time
                    self.rec.AcceptWaveform(chunk)  # still feed the sound to Vosk
                    partial = json.loads(self.rec.PartialResult()).get("partial", "")  # see what Vosk thinks it's hearing so far
                said = recent_speech[-1][0].lower() if recent_speech else ""  # what did the robot last say?
                if STOP_RE.search(partial) and "stop" not in said and self.on_stop:  # heard 'stop' and the robot didn't say 'stop' itself?
                    self.on_stop()  # EMERGENCY STOP right away
                    with self.rec_lock:  # lock the recognizer so two threads don't use it at the same time
                        self.rec.Reset()  # clear the recognizer, start fresh
                pcm.clear()  # forget the audio (it was the robot talking)
                quiet_since = None  # forget when the silence started
                continue  # skip the rest and go to the next round of the loop

            level = self._level(chunk)  # how loud is this chunk?
            pcm.extend(chunk)  # add this chunk to the sentence audio
            if len(pcm) > self.RATE * 2 * 10:                # keep at most 10 s
                del pcm[:-self.RATE * 2 * 10]  # too long (10s+)? keep only the last 10 seconds
            with self.rec_lock:  # lock the recognizer so two threads don't use it at the same time
                done = self.rec.AcceptWaveform(chunk)  # give the chunk to Vosk; True = Vosk thinks the sentence ended
                raw = self.rec.Result() if done else None  # if ended, get the final text
                partial = "" if done else json.loads(self.rec.PartialResult()).get("partial", "")  # if not ended, get what it's hearing so far

            if done:  # Vosk says the sentence ended?
                self._finish(raw, bytes(pcm))  # send the sentence off
                pcm.clear(); quiet_since = None; stop_fired = False  # reset everything for the next sentence
                continue  # skip the rest and go to the next round of the loop

            # Safety: act on "stop" the moment it appears, mid-sentence.
            if not stop_fired and STOP_RE.search(partial) and not VOICE_OFF_RE.search(partial) \
                    and "voice" not in partial and self.on_stop:  # ...and it's not 'stop voice', and someone is listening for stop?
                stop_fired = True  # remember we already fired stop
                self.on_stop()  # EMERGENCY STOP the moment 'stop' is heard

            # Fast end of speech: a short pause after words = command finished.
            if level < max(noise_floor * 2.5, 350):  # is it quiet right now?
                noise_floor = 0.95 * noise_floor + 0.05 * level if level > 0 else noise_floor  # slowly update the background noise guess
                if partial and quiet_since is None:  # words were heard and silence just started?
                    quiet_since = time.time()  # remember when the silence started
                if partial and quiet_since and time.time() - quiet_since >= END_OF_SPEECH_SECS:  # words heard + quiet long enough = you finished talking
                    with self.rec_lock:  # lock the recognizer so two threads don't use it at the same time
                        raw = self.rec.FinalResult()  # get Vosk's final text
                        self.rec.Reset()  # clear the recognizer, start fresh
                    self._finish(raw, bytes(pcm))  # send the sentence off
                    pcm.clear(); quiet_since = None; stop_fired = False  # reset everything for the next sentence
                elif not partial and len(pcm) > self.RATE * 2 * 1.5:  # no words and just silence for 1.5s+?
                    del pcm[:-self.RATE * 2 // 2]               # silence: keep only the last 0.5 s
            else:  # otherwise (if the 'if' above was not true) do this
                quiet_since = None  # forget when the silence started

    def next_utterance(self, timeout=None):  # gets the next finished sentence
        try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
            return self.utterances.get(timeout=timeout)  # wait for one (up to 'timeout' seconds)
        except queue.Empty:  # the queue was empty (nothing waiting)
            return None  # give back nothing


def whisper_text_from_pcm(pcm):  # asks Whisper about audio the fast listener already recorded
    """Whisper second opinion on audio the fast listener already recorded."""  # short description of this function
    if not pcm:  # no audio?
        return ""  # give back empty text (meaning: nothing heard)
    return whisper_transcribe(sr.AudioData(pcm, 16000, 2))  # wrap the audio and give it to Whisper


# ===================== AI VOICE FILTER =====================
# A small AI layer between the microphone and the robot. It runs entirely
# on this PC (no internet, no extra services). For every sentence it hears:
#
#   1. SAFETY     "stop" / "berhenti" -> emergency stop at once, nothing else checked.
#   2. CLEAN      throw away noise ("um", "uh") and the robot's own voice echoing back.
#   3. CORRECT    straighten out misheard words: each word is compared with the
#                 robot's vocabulary by spelling AND by sound
#                 ("clothes grape" -> "close grip", "battle" -> "bottle").
#   4. ESTIMATE   score every command against the corrected sentence and turn the
#                 scores into a confidence (%) for each command.
#   5. DECIDE     very sure -> run it; fairly sure -> ask "Did you mean ...?";
#                 not sure -> ignore it (chatter) or ask you to repeat.

ACCEPT_CONFIDENCE = 0.75  # confidence (0-1) needed to run without asking
ACCEPT_MATCH = 0.85       # ...and how well the words must match (0-1)
CONFIRM_MATCH = 0.60      # match this good: ask "Did you mean ...?"
CONFIRM_GUESSES = True    # False = never ask, just run confirm-level guesses
WORD_FIX_SCORE = 0.72     # how alike a word must be to get corrected (0-1)
ECHO_WINDOW = 4.0         # seconds after the robot talks to ignore its echo
REPEAT_COOLDOWN = 2.0     # ignore the same command heard twice this fast
MAX_EXTRA_WORDS = 4       # more unrelated words than this = conversation, ignore
SHARPNESS = 25.0          # how strongly the best score beats the others

NOISE_PHRASES = {"you", "uh", "um", "hmm", "ah", "oh", "the", "a", "and", "yeah",  # sounds that are just noise, not commands
                 "thanks for watching", "thank you for watching"}  # more noise phrases (Whisper sometimes 'hears' these in silence)
FILLERS = {"please", "pls", "tolong", "can", "could", "would", "you", "now", "hey",  # filler words that mean nothing for the robot; they get removed
           "uh", "um", "okay", "ok", "the", "a", "an", "dong", "deh", "lah", "just",  # more filler words (some Indonesian too)
           "kinova", "robot's", "let's", "lets", "i", "want", "need", "your"}  # more filler words
# Known mistakes of speech recognition, plus Indonesian words.
SOUNDALIKE = {  # list of misheard / Indonesian words -> the right command word
    "clothes": "close", "cloth": "close", "closed": "close", "claws": "close",  # words that sound like 'close'
    "clause": "close", "tutup": "close",  # more 'close' (tutup = close in Indonesian)
    "buka": "open", "opened": "open", "opening": "open",  # words for 'open' (buka = open)
    "grape": "grip", "grab": "grip", "gripper": "grip", "grips": "grip", "crip": "grip",  # words that sound like 'grip'
    "grippe": "grip", "capit": "grip",  # more 'grip' (capit = gripper)
    "pulang": "home", "homes": "home", "hum": "home", "hom": "home",  # words for 'home' (pulang = go home)
    "botol": "bottle", "bottles": "bottle", "battle": "bottle",  # words for 'bottle' (botol)
    "tiket": "ticket", "tickets": "ticket", "tiketnya": "ticket",  # words for 'ticket' (tiket)
    "orang": "person", "persons": "person", "people": "person",  # words for 'person' (orang)
    "ambil": "take", "kasih": "give", "beri": "give", "berikan": "give",  # take / give in Indonesian
    "mundur": "retract", "tarik": "retract", "retracts": "retract", "retracted": "retract",  # words for 'retract' (mundur = move back)
    "one": "1", "won": "1", "satu": "1", "first": "1",  # words for the number 1
    "two": "2", "dua": "2", "second": "2",  # words for the number 2
    "nol": "zero", "hero": "zero", "zeros": "zero", "0": "zero", "sero": "zero",  # words for 'zero' (nol, and the digit 0)
    "packing": "packaging", "package": "packaging", "packages": "packaging",  # words for 'packaging'
    "souvenirs": "souvenir", "suvenir": "souvenir",  # words for 'souvenir'
    "angle": "angular", "angler": "angular",  # words for 'angular'
    "statues": "status", "statue": "status",  # words for 'status'
    "berhenti": "stop", "stopp": "stop",  # words for 'stop' (berhenti = stop)
    "ke": "to", "dari": "from", "baru": "new", "posisi": "position",  # small Indonesian words: to, from, new, position
}  # end of the list
STOP_RE = re.compile(r"\b(stop|emergency|halt|freeze|berhenti)\b")  # pattern that finds emergency words anywhere in a sentence
VOICE_OFF_RE = re.compile(r"\b(stop voice|disable voice|voice off|voice stop)\b")  # pattern that finds 'turn voice off' phrases
YES_WORDS = {"yes", "yeah", "yep", "yup", "ya", "iya", "betul", "benar", "correct",  # words that mean YES (for 'Did you mean...?')
             "right", "sure", "confirm", "affirmative", "go", "ok", "okay"}  # more YES words
NO_WORDS = {"no", "nope", "nah", "tidak", "nggak", "gak", "enggak", "cancel", "batal", "wrong"}  # words that mean NO

# id, GUI method, phrases you can say, what the robot says, moves the arm?
VOICE_COMMANDS = [  # THE COMMAND LIST: (id, function to run, what you can say, what robot says, does it move?)
    ("voice_off", None, ["stop voice", "disable voice", "voice off"], "Voice control stopped", False),  # turn voice control off
    ("connect", "connect_robot", ["connect", "connect robot", "connect to robot"], "Connecting to robot", False),  # connect to the robot
    ("disconnect", "disconnect_robot", ["disconnect", "disconnect robot"], "Disconnecting robot", False),  # disconnect from the robot
    ("emergency_stop", "emergency_stop", ["emergency stop", "stop robot", "stop"], "Emergency stop", False),  # emergency stop
    ("status", None, ["status", "robot status"], "", False),  # say if the robot is connected
    ("home", "move_home", ["home", "home position", "go home"], "Moving to home position", True),  # go to home position
    ("retract", "move_retract", ["retract", "retract position"], "Moving to retract position", True),  # go to retract position
    ("zero", "move_zero", ["zero", "zero position"], "Moving to zero position", True),  # go to zero position
    ("packaging", "move_packaging", ["packaging", "packaging position"], "Moving to packaging position", True),  # go to packaging position
    ("open_grip", "gripper_open", ["open grip", "open gripper"], "Opening grip", True),  # open the gripper
    ("close_grip", "gripper_close", ["close grip", "close gripper"], "Closing grip", True),  # close the gripper
    ("security_1", "run_security_sequence", ["security sequence 1", "sequence 1"], "Starting security sequence one", True),  # run security sequence 1
    ("security_2", "run_security_sequence_2", ["security sequence 2", "sequence 2"], "Starting security sequence two", True),  # run security sequence 2
    ("angular_new", "angular_action_new", ["angular action new", "new angular action"], "Starting new angular action", True),  # run the NEW angular action
    ("angular", "angular_action", ["angular action"], "Starting angular action", True),  # run the old angular action
    ("bottle_sequence", "run_bottle_sequence", ["bottle sequence", "full bottle sequence", "take bottle"], "Starting bottle sequence", True),  # run the whole bottle sequence
    ("go_take_bottle", "go_to_take_bottle", ["go to take bottle", "go take bottle"], "Going to take bottle position", True),  # only move to the take-bottle spot
    ("retract_bottle", "retract_from_bottle", ["retract from bottle"], "Retracting from bottle", True),  # move back from the bottle
    ("go_person_bottle", "go_to_person_bottle", ["go to person bottle", "bring bottle to person"], "Going to person bottle position", True),  # bring the bottle to the person
    ("give_person_bottle", "give_to_person_bottle", ["give to person bottle", "give bottle to person", "give bottle"], "Giving bottle to person", True),  # hand the bottle over
    ("retract_giving", "retract_from_giving", ["retract from giving"], "Retracting from giving position", True),  # move back after giving
    ("souvenir_sequence", "run_souvenir_sequence", ["souvenir sequence", "full souvenir sequence", "souvenir"], "Starting souvenir sequence", True),  # run the whole souvenir sequence
    ("go_person", "go_to_person", ["go to person"], "Going to person position", True),  # move to the person
    ("give_ticket", "give_ticket", ["give ticket", "give person ticket", "give ticket to person"], "Giving ticket", True),  # hand over the ticket
    ("retract_person", "retract_from_person", ["retract from person"], "Retracting from person", True),  # move back from the person
]  # end of the command list
COMMANDS_BY_ID = {c[0]: c for c in VOICE_COMMANDS}  # same list, but you can look a command up by its id


def split_numbers(text):  # splits numbers off words: 'test1' -> 'test 1'
    """'test1' -> 'test 1', 'pose01' -> 'pose 1', 'test 007' -> 'test 7'
    (used on both robot action names and what was heard, so they line up)."""  # (end of the description)
    t = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", str(text).lower())  # put a space between letters and numbers
    return re.sub(r"\b0+(\d)", r"\1", t)  # remove leading zeros: '01' -> '1'

# ---- Movements added automatically from the robot ----
# When you click Connect, every action saved in the Kinova Web App is read
# from the robot. Each one gets a button in the "Robot Actions" tab and a voice
# command that is simply its name (save "Wave" -> say "wave").
AUTO_ADD_ROBOT_ACTIONS = True   # False = only the commands written above
AUTO_ACTIONS_CONFIRM = True     # always ask "Did you mean ...?" before running one
# Saved actions that already have their own voice command above (not added twice).
ACTIONS_WITH_VOICE = {"home", "retract", "zero", "packaging", "going to take bottle",  # robot actions that ALREADY have a voice command (so they aren't added twice)
                      "retract from bottle", "going to person bottle", "giving to person bottle",  # more of them
                      "retract from giving", "going to person", "giving to person",  # more of them
                      "retract from person"}  # end of that list
AUTO_COMMANDS = []              # filled in on Connect


def clean_phrase(name):  # cleans a robot action name so it can be spoken
    """'Pick_Up-Box 2!' -> 'pick up box 2' (same cleaning the heard words get)."""  # short description of this function
    t = re.sub(r"[^\w\s]", " ", str(name).lower().replace("_", " ").replace("-", " "))  # lowercase, turn _ and - into spaces, remove symbols
    words = [SOUNDALIKE.get(w, w) for w in split_numbers(t).split()]  # fix misheard/Indonesian words and split numbers off
    return " ".join(w for w in words if w not in FILLERS)  # drop filler words and join back into one phrase


def make_auto_commands(action_names):  # turns the robot's saved actions into new voice commands
    """Turn the robot's saved action names into voice commands."""  # short description of this function
    builtin = {p for c in VOICE_COMMANDS for p in c[2]}  # all phrases that already exist
    known = {clean_phrase(n) for n in ACTIONS_WITH_VOICE}  # robot actions that already have a voice command
    cmds, seen = [], set()  # new commands list, and phrases we've already used
    for name in action_names:  # for every saved action on the robot...
        phrase = clean_phrase(name)  # ...make a speakable phrase from its name
        if not phrase or phrase in builtin or phrase in known or phrase in seen:  # empty, or already exists? skip it
            continue  # skip the rest and go to the next round of the loop
        seen.add(phrase)  # remember this phrase is now taken
        cmds.append((f"auto:{name}", f"auto:{name}", [phrase], f"Running {name}", True))  # add it as a new voice command (id starts with 'auto:')
    return cmds  # give back the new commands


def label_of(cmd_id):  # turns a command id into readable text
    if cmd_id.startswith("auto:"):  # a robot action?
        return cmd_id[5:]  # just use its name (cut off 'auto:')
    return cmd_id.replace("_", " ")  # 'close_grip' -> 'close grip'


def sound_key(word):  # makes a 'sound code' of a word so we can compare how words SOUND
    """Rough 'how it sounds' code: 'grape' and 'grip' both become 'krp'."""  # short description of this function
    w = word.lower()  # lowercase
    for a, b in (("ph", "f"), ("ck", "k"), ("qu", "kw"), ("th", "t"), ("wh", "w"),  # swap letters that sound the same: ph->f, ck->k, ...
                 ("gh", "g"), ("sh", "s"), ("ch", "s"), ("x", "ks"), ("c", "k"),  # ...more of those swaps...
                 ("q", "k"), ("z", "s"), ("v", "f"), ("g", "k"), ("d", "t"), ("b", "p")):  # ...and the last ones (g->k, d->t, b->p)
        w = w.replace(a, b)  # do the swap
    if not w:  # nothing left?
        return ""  # give back empty text (meaning: nothing heard)
    key = w[0] + "".join(ch for ch in w[1:] if ch not in "aeiouyhw")  # keep the first letter, drop vowels after it
    return re.sub(r"(.)\1+", r"\1", key)        # 'tt' -> 't'


def word_similarity(a, b):  # gives a 0-1 score of how alike two words are
    """0-1: how alike two words look and sound."""  # short description of this function
    if a == b:  # exactly the same word?
        return 1.0  # perfect score
    if a.isdigit() or b.isdigit():  # one of them is a number?
        return 0.0  # numbers must match exactly, so score 0
    spelling = difflib.SequenceMatcher(None, a, b).ratio()  # how alike the SPELLING is (0-1)
    ka, kb = sound_key(a), sound_key(b)  # make sound codes for both words
    sound = difflib.SequenceMatcher(None, ka, kb).ratio() if ka and kb else 0.0  # how alike they SOUND (0-1)
    return 0.45 * spelling + 0.55 * sound  # final score: 45% spelling + 55% sound


class VoiceFilter:  # THE AI FILTER (the brain that checks what you said)
    """The AI layer. decide() returns ("run", id), ("confirm", id),
    ("ignore", reason) or ("unknown", reason); self.explain says why."""  # (end of the description)

    def __init__(self):  # set up the filter
        self.explain = ""  # no explanation yet
        self.enabled = True  # AI filter ON (the "AI filter" checkbox in the window changes this)
        self.refresh()  # build the command list

    def refresh(self):  # rebuilds the command list (e.g. after robot actions are loaded)
        """(Re)build the command list - called again after Connect adds robot actions."""  # short description of this function
        commands = VOICE_COMMANDS + AUTO_COMMANDS  # built-in commands + the ones from the robot
        self.by_id = {c[0]: c for c in commands}  # lookup table: id -> command
        self.vocab = sorted({w for c in commands for p in c[2] for w in p.split()})  # every word used in any command (the vocabulary)
        self.long_vocab = [v for v in self.vocab if len(v) >= 3 and not v.isdigit()]  # same, but only words with 3+ letters (fixing tiny words is risky)
        self.commands = commands  # save the list

    # ---- step 3: straighten out the words ----
    def correct(self, text):  # STEP 3: straightens out misheard words
        """'Clothes the grape, please!' -> ['close', 'grip']"""  # short description of this function
        t = str(text).lower().replace("-", " ")  # lowercase and turn '-' into spaces
        t = re.sub(r"[^\w\s']", " ", t)  # remove symbols like , . !
        raw = [SOUNDALIKE.get(w, w) for w in split_numbers(t).split()]  # split into words, fix known misheard/Indonesian words
        raw = [w for w in raw if w not in FILLERS]  # remove filler words like 'please', 'the'
        # Words split in two by mistake: "re track" -> "retract", "sue veneer" -> "souvenir"
        merged, i = [], 0  # new word list, start at word 0
        while i < len(raw):  # go through the words
            if i + 1 < len(raw) and raw[i] not in self.vocab:  # this word is unknown and there's a next word?
                joined = raw[i] + raw[i + 1]  # try gluing it to the next word ('re' + 'track')
                best = max(self.long_vocab, key=lambda v: word_similarity(joined, v))  # find the most similar command word
                if word_similarity(joined, best) >= 0.8:  # glued word looks like a command word?
                    merged.append(best)  # use that word ('retract')
                    i += 2  # skip both words
                    continue  # skip the rest and go to the next round of the loop
            merged.append(raw[i])  # keep the word as it is
            i += 1  # next word
        out = []  # final word list
        for w in merged:  # for each word...
            # Fix a word only towards a real (3+ letter) command word, so
            # "today" or "tea" never turn into "to".
            if w not in self.vocab and len(w) > 2:  # unknown word with 3+ letters?
                best = max(self.long_vocab, key=lambda v: word_similarity(w, v))  # find the most similar command word
                if word_similarity(w, best) >= WORD_FIX_SCORE:  # similar enough?
                    w = best  # replace it ('clothes' -> 'close')
            # "sequence to" / "sequence too" means sequence 2
            if out and out[-1] == "sequence" and w in ("to", "too", "tu", "do"):  # special case: 'sequence to' / 'sequence too'...
                w = "2"  # ...means 'sequence 2'
            out.append(w)  # add the word
        return out  # give back the fixed words

    # ---- step 2: noise and echo ----
    @staticmethod  # this function doesn't need 'self' (it doesn't use the window's data)
    def is_noise(words):  # is this just noise?
        joined = " ".join(words)  # join the words
        return len(joined) < 2 or joined in NOISE_PHRASES  # too short, or a known noise phrase -> noise

    def is_echo(self, text):  # is this the robot's own voice?
        """Is this just the robot's own voice coming back through the mic?"""  # short description of this function
        # FIX: compare with the robot's EXACT sentence (not the 'corrected' one), and be strict,
        # so "close grip" is no longer mistaken for the robot saying "Opening gripper".
        plain = lambda s: " ".join(re.sub(r"[^\w\s]", " ", str(s).lower()).split())  # lowercase, no punctuation
        heard = plain(text)  # what we heard, as plain text
        if not heard:  # nothing heard?
            return False  # stop and answer 'no / it failed'
        now = time.time()  # current time
        for said, start, end in list(recent_speech):  # check everything the robot said recently
            if end != float("inf") and now - end > ECHO_WINDOW:  # finished talking too long ago? skip it
                continue  # skip the rest and go to the next round of the loop
            if end == float("inf") and now - start > 30:  # stuck sentence that never finished? ignore it
                continue  # skip the rest and go to the next round of the loop
            said_p = plain(said)  # what the robot said, as plain text
            if not said_p:  # empty?
                continue  # skip it
            if difflib.SequenceMatcher(None, heard, said_p).ratio() >= 0.85:  # (almost) the same sentence?
                return True  # yes: it's the robot's own voice
            if len(heard.split()) >= 3 and heard in said_p:  # a long piece of the robot's sentence?
                return True  # yes: it's the robot's own voice
        return False  # stop and answer 'no / it failed'

    # ---- step 4: estimate the command ----
    @staticmethod  # this function doesn't need 'self' (it doesn't use the window's data)
    def match(words, phrase):  # STEP 4a: scores how well the heard words fit ONE command phrase
        """0-1: how well the heard words fit one command phrase.
        Every phrase word must be found; unrelated extra words cost a bit."""  # (end of the description)
        pw = phrase.split()  # split the phrase into words
        if not words:  # nothing heard?
            return 0.0, len(words)  # score 0
        used = set()  # heard words we've already matched
        total = 0.0  # running total of word scores
        for p in pw:  # for each word of the command...
            best, best_i = 0.0, None  # best match so far: none
            for i, w in enumerate(words):  # ...look at every heard word
                if i in used:  # already used for another word?
                    continue  # skip the rest and go to the next round of the loop
                s = word_similarity(w, p)  # how alike are they?
                if s > best:  # better than the best so far?
                    best, best_i = s, i  # remember it
            if best_i is not None and best >= 0.6:  # found a good enough match (0.6+)?
                used.add(best_i)  # mark that heard word as used
                total += best  # add its score (otherwise the command word counts as MISSING)
            # else: this command word was NOT said ("rotate" is not "open"),
            # so it counts as missing - not as "a bit similar".
        coverage = total / len(pw)  # coverage = how much of the command was said (0-1)
        extra = len(words) - len(used)  # how many heard words didn't belong to this command
        return coverage * (1 - 0.08 * min(extra, 6)) + 0.002 * len(pw), extra  # final score: coverage, minus 8% per extra word, plus a tiny bonus for longer commands

    def estimate(self, alternatives):  # STEP 4b: scores EVERY command and turns scores into % confidence
        """Score every command over all of Google's guesses.
        Returns a list of (confidence, match, id, extra_words), best first."""  # (end of the description)
        scores = {}  # best score per command
        for rank, alt in enumerate(alternatives[:5]):  # for each of Google/Whisper's guesses (max 5)...
            words = self.correct(alt)  # ...fix the words
            for cid, _m, phrases, _s, _mv in self.commands:  # for each command...
                if cid in ("voice_off", "emergency_stop"):  # stop / voice off are handled earlier
                    continue                  # those go through the safety step
                for p in phrases:  # for each way of saying that command...
                    m, extra = self.match(words, p)  # ...score it
                    m -= 0.03 * rank          # Google's 1st guess counts a bit more
                    if cid not in scores or m > scores[cid][0]:  # best score for this command so far?
                        scores[cid] = (m, extra)  # save it
        if not scores:  # nothing scored?
            return []  # give back an empty list (nothing found)
        top = max(m for m, _ in scores.values())  # highest score
        weights = {cid: math.exp(SHARPNESS * (m - top)) for cid, (m, _) in scores.items()}  # softmax: turn scores into weights (the best one gets most)
        total = sum(weights.values())  # add up all weights
        ranked = [(weights[cid] / total, m, cid, extra) for cid, (m, extra) in scores.items()]  # each command's % = its weight / total
        return sorted(ranked, key=lambda x: x[0], reverse=True)  # sort: most likely command first

    # ---- step 5: decide ----
    def decide_without_filter(self, alts):  # AI filter OFF: no correction, no guessing, no confidence
        for alt in alts[:2]:  # safety stays on even without the filter:
            low = " ".join(re.sub(r"[^\w\s]", " ", alt.lower()).split())  # lowercase, remove punctuation
            if VOICE_OFF_RE.search(low):  # 'stop voice' / 'voice off'?
                return ("run", "voice_off")  # turn voice control off
            if STOP_RE.search(low):  # 'stop' / 'berhenti' / 'emergency'?
                return ("run", "emergency_stop")  # EMERGENCY STOP
        top = alts[0]  # the best guess
        text = " ".join(re.sub(r"[^\w\s]", " ", top.lower()).split())  # 'Close grip.' -> 'close grip'
        for cid, _m, phrases, _s, _mv in self.commands:  # check every command...
            if text in phrases:  # ...is the text EXACTLY one of its phrases?
                self.explain = f"'{top}' -> exact match '{text}' (AI filter OFF)"  # explanation for the log
                return ("run", cid)  # exact match: run it
        self.explain = f"'{top}' -> no exact match, nothing done (AI filter OFF)"  # explanation for the log
        return ("ignore", f"no exact match for '{top}' (AI filter OFF)")  # not exact: do nothing

    def decide(self, alternatives):  # STEP 5: the main decision - run, ask, or ignore
        alts = [a for a in alternatives if a and a.strip()]  # drop empty guesses
        self.explain = ""  # clear the explanation
        if not alts:  # nothing heard?
            return ("ignore", "nothing heard")  # ignore
        if not self.enabled:  # AI filter switched off with the checkbox?
            return self.decide_without_filter(alts)  # then only exact commands run

        # 1. Safety first: "stop" never waits for anything.
        for alt in alts[:2]:  # STEP 1 safety: check the top 2 guesses...
            low = " ".join(self.correct(alt))  # ...cleaned up
            if VOICE_OFF_RE.search(low):  # 'stop voice' / 'voice off'?
                return ("run", "voice_off")  # turn voice control off
            if STOP_RE.search(low):  # 'stop' / 'berhenti' / 'emergency'?
                return ("run", "emergency_stop")  # EMERGENCY STOP right away, no more checks

        top = alts[0]  # the best guess
        words = self.correct(top)  # clean it up
        if self.is_noise(words):  # just noise?
            return ("ignore", f"noise: '{top}'")  # ignore it
        if self.is_echo(top):  # the robot's own voice?
            return ("ignore", f"robot's own voice: '{top}'")  # ignore it

        ranked = self.estimate(alts)  # score all commands
        if not ranked:  # nothing?
            return ("ignore", f"no command in '{top}'")  # ignore
        conf, match, cid, extra = ranked[0]  # best command: confidence, match score, id, extra words
        second = ranked[1] if len(ranked) > 1 else (0.0, 0.0, "-", 0)  # second-best command (for the log)
        fixed = " ".join(words)  # the corrected sentence
        self.explain = (f"'{top}' -> corrected '{fixed}' -> best guess '{label_of(cid)}' "  # write the explanation shown in the log...
                        f"{conf:.0%} (match {match:.2f}); next '{label_of(second[2])}' {second[0]:.0%}")  # ...e.g. 'close grip 99%; next open grip 1%'

        if extra > MAX_EXTRA_WORDS:  # too many extra words?
            return ("ignore", f"sounds like conversation: '{top}'")  # it's just conversation, ignore
        if match >= ACCEPT_MATCH and conf >= ACCEPT_CONFIDENCE:  # great match AND confident?
            if cid.startswith("auto:") and AUTO_ACTIONS_CONFIRM:  # but it's a robot action found automatically?
                return ("confirm", cid)   # robot actions found automatically: always ask
            return ("run", cid)  # RUN the command
        if match >= CONFIRM_MATCH and conf >= 0.4:  # decent match?
            moves = self.by_id[cid][4]  # does this command move the arm?
            return ("confirm", cid) if (moves and CONFIRM_GUESSES) else ("run", cid)  # moves -> ask 'Did you mean...?' first; doesn't move -> just run
        if match >= 0.4 and extra <= 2:  # weak match but a short sentence?
            # Short, uses a robot word ("rotate GRIPPER"), but isn't a known command.
            return ("unknown", top.strip(" .!?"))  # 'I don't know that command'
        return ("ignore", f"no command in '{top}'")  # anything else: ignore quietly

    def answer_of(self, alternatives):  # reads your yes/no answer to 'Did you mean...?'
        """'yes', 'no', 'stop' or None for a reply to 'did you mean...?'"""  # short description of this function
        for alt in alternatives[:3]:  # check the top 3 guesses
            low = " ".join(self.correct(alt))  # clean it up
            if STOP_RE.search(low):  # 'stop'?
                return "stop"  # answer: stop
            t = re.sub(r"[^\w\s']", " ", alt.lower()).split()  # split into plain words
            if any(w in NO_WORDS for w in t):  # any NO word?
                return "no"  # answer: no
            if any(w in YES_WORDS for w in t):  # any YES word?
                return "yes"  # answer: yes
        return None  # give back nothing


class KinovaGUI:  # THE WINDOW (the robot control app)
    def __init__(self, root):  # set up the app
        self.root = root  # remember the window
        self.root.title("Kinova Robotic Arm Control")  # window title
        self.root.geometry("900x700")  # window size
        self.root.resizable(True, True)  # let the user resize it

        self.base = None  # robot connection: not connected yet
        self.base_cyclic = None  # robot low-level connection: not yet
        self.router = None  # robot network router: not yet
        self.device_conn = None  # robot connection object: not yet
        self.connected = False  # not connected
        self.voice_active = False  # voice control is off
        self.voice_thread = None  # no voice thread yet
        self.voice_filter = VoiceFilter()  # make the AI filter
        self.last_voice_cmd = (None, 0.0)  # last voice command and when (to ignore doubles)

        self.setup_ui()  # build the window's contents

    def setup_ui(self):  # builds the whole window
        main_frame = ttk.Frame(self.root, padding="10")  # main container with 10px padding
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))  # place it, stretched to fill the window

        self.root.columnconfigure(0, weight=1)  # let column 0 grow when the window resizes
        self.root.rowconfigure(0, weight=1)  # let row 0 grow too
        main_frame.columnconfigure(0, weight=1)  # let the container's column grow
        main_frame.rowconfigure(2, weight=1)  # let the log area (row 2) grow

        self.create_connection_frame(main_frame)  # build the Connection bar
        self.create_status_frame(main_frame)  # build the Status area + log
        self.create_button_panel(main_frame)  # build the robot buttons

    def create_connection_frame(self, parent):  # builds the Connection bar at the top
        conn_frame = ttk.LabelFrame(parent, text="Connection", padding="5")  # a box titled 'Connection'
        conn_frame.grid(row=0, column=0, sticky=(tk.W, tk.E), pady=(0, 5))  # place it at the top
        conn_frame.columnconfigure(1, weight=1)  # let the IP box stretch
        conn_frame.columnconfigure(3, weight=1)  # let the User box stretch
        conn_frame.columnconfigure(5, weight=1)  # let the Pass box stretch

        ttk.Label(conn_frame, text="IP:").grid(row=0, column=0, padx=(0, 5))  # 'IP:' label
        self.ip_var = tk.StringVar(value="192.168.2.10")  # the robot's IP address (default 192.168.2.10)
        ttk.Entry(conn_frame, textvariable=self.ip_var, width=15).grid(row=0, column=1, sticky=(tk.W, tk.E))  # text box for the IP

        ttk.Label(conn_frame, text="User:").grid(row=0, column=2, padx=(10, 5))  # 'User:' label
        self.user_var = tk.StringVar(value="admin")  # username (default admin)
        ttk.Entry(conn_frame, textvariable=self.user_var, width=10).grid(row=0, column=3, sticky=(tk.W, tk.E))  # text box for the username

        ttk.Label(conn_frame, text="Pass:").grid(row=0, column=4, padx=(10, 5))  # 'Pass:' label
        self.pass_var = tk.StringVar(value="admin")  # password (default admin)
        ttk.Entry(conn_frame, textvariable=self.pass_var, width=10, show="*").grid(row=0, column=5, sticky=(tk.W, tk.E))  # text box for the password (shows ***)

        self.connect_btn = ttk.Button(conn_frame, text="Connect", command=self.connect_robot)  # the Connect button
        self.connect_btn.grid(row=0, column=6, padx=(10, 0))  # place it

        self.disconnect_btn = ttk.Button(conn_frame, text="Disconnect", command=self.disconnect_robot, state=tk.DISABLED)  # the Disconnect button (grey until connected)
        self.disconnect_btn.grid(row=0, column=7, padx=(5, 0))  # place it

        self.voice_btn = ttk.Button(conn_frame, text="Start Voice", command=self.toggle_voice_control)  # the Start Voice button
        self.voice_btn.grid(row=0, column=8, padx=(5, 0))  # place it

        self.ai_filter_var = tk.BooleanVar(value=True)  # checkbox state: ticked = AI filter ON
        ttk.Checkbutton(conn_frame, text="AI filter", variable=self.ai_filter_var,
                        command=self.toggle_ai_filter).grid(row=0, column=9, padx=(10, 0))  # the 'AI filter' checkbox

    def toggle_ai_filter(self):  # the 'AI filter' checkbox calls this
        on = self.ai_filter_var.get()  # ticked or not?
        self.voice_filter.enabled = on  # switch the filter on/off
        if on:  # turned on?
            self.log("AI filter turned ON - misheard commands are corrected")  # write it in the log
        else:  # turned off
            self.log("AI filter turned OFF - only EXACT commands run (stop still works)")  # write it in the log

    def create_status_frame(self, parent):  # builds the Status area and the log box
        status_frame = ttk.LabelFrame(parent, text="Status", padding="5")  # a box titled 'Status'
        status_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=(0, 5))  # place it under the Connection bar
        status_frame.columnconfigure(0, weight=1)  # let it stretch

        self.status_var = tk.StringVar(value="Disconnected")  # status text, starts as 'Disconnected'
        status_label = ttk.Label(status_frame, textvariable=self.status_var, font=("Arial", 10, "bold"))  # the label that shows the status in bold
        status_label.grid(row=0, column=0, sticky=tk.W)  # place it

        self.log_area = scrolledtext.ScrolledText(parent, height=8, wrap=tk.WORD, state=tk.DISABLED)  # the log box (scrolling text, read-only)
        self.log_area.grid(row=2, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(0, 5))  # place it, it grows with the window

    def create_button_panel(self, parent):  # builds the robot control buttons
        btn_frame = ttk.LabelFrame(parent, text="Robot Control", padding="5")  # a box titled 'Robot Control'
        btn_frame.grid(row=3, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(0, 5))  # place it at the bottom
        btn_frame.columnconfigure(0, weight=1)  # let column 0 stretch
        btn_frame.columnconfigure(1, weight=1)  # let column 1 stretch
        btn_frame.columnconfigure(2, weight=1)  # let column 2 stretch
        btn_frame.columnconfigure(3, weight=1)  # let column 3 stretch
        btn_frame.rowconfigure(0, weight=1)  # let the tabs area grow

        nb = ttk.Notebook(btn_frame)  # make the tabs (Positions, Gripper, ...)
        nb.grid(row=0, column=0, columnspan=4, sticky=(tk.W, tk.E, tk.N, tk.S))  # place the tabs

        self.create_position_tab(nb)  # build the Positions tab
        self.create_gripper_tab(nb)  # build the Gripper tab
        self.create_sequence_tab(nb)  # build the Sequences tab
        self.create_bottle_tab(nb)  # build the Bottle tab
        self.create_souvenir_tab(nb)  # build the Souvenir tab
        self.create_robot_actions_tab(nb)  # build the Robot Actions tab (actions loaded from the robot)

        btn_frame.rowconfigure(1, weight=0)  # the bottom row doesn't grow
        self.all_stop_btn = ttk.Button(btn_frame, text="EMERGENCY STOP", command=self.emergency_stop, style="Danger.TButton")  # the big red EMERGENCY STOP button
        self.all_stop_btn.grid(row=1, column=0, columnspan=4, sticky=(tk.W, tk.E), pady=(5, 0))  # place it across the full width at the bottom

        style = ttk.Style()  # get the style settings
        style.configure("Danger.TButton", foreground="white", background="red", font=("Arial", 10, "bold"))  # make the emergency button white text on red, bold

    def create_position_tab(self, nb):  # builds the Positions tab
        tab = ttk.Frame(nb, padding="10")  # make a new empty tab page
        nb.add(tab, text="Positions")  # add it with the name 'Positions'

        ttk.Label(tab, text="Predefined Positions", font=("Arial", 10, "bold")).grid(row=0, column=0, columnspan=2, pady=(0, 10))  # title inside the tab

        row = 1  # start putting buttons from row 1 (row 0 has the title)
        for text, cmd in [  # list of (button text, what the button does) - one button per item:
            ("Home Position", self.move_home),  # Home button -> move_home
            ("Retract Position", self.move_retract),  # Retract button -> move_retract
            ("Zero Position", self.move_zero),  # Zero button -> move_zero
            ("Packaging Position", self.move_packaging),  # Packaging button -> move_packaging
        ]:  # end of the list
            btn = ttk.Button(tab, text=text, command=cmd)  # make the button
            btn.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=2)  # place the button in its row, stretched to full width
            row += 1  # next button goes one row lower

    def create_gripper_tab(self, nb):  # builds the Gripper tab
        tab = ttk.Frame(nb, padding="10")  # make a new empty tab page
        nb.add(tab, text="Gripper")  # add it with the name 'Gripper'

        ttk.Label(tab, text="Gripper Control", font=("Arial", 10, "bold")).grid(row=0, column=0, columnspan=2, pady=(0, 10))  # title inside the tab

        row = 1  # start putting buttons from row 1 (row 0 has the title)
        for text, cmd in [  # list of (button text, what the button does) - one button per item:
            ("Open Gripper", self.gripper_open),  # Open Gripper button
            ("Close Gripper", self.gripper_close),  # Close Gripper button
            ("Open Grip Position", self.open_grip_position),  # button: go to the saved 'open grip' position
            ("Close Grip Position", self.close_grip_position),  # button: go to the saved 'close grip' position
        ]:  # end of the list
            btn = ttk.Button(tab, text=text, command=cmd)  # make the button
            btn.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=2)  # place the button in its row, stretched to full width
            row += 1  # next button goes one row lower

    def create_sequence_tab(self, nb):  # builds the Sequences tab
        tab = ttk.Frame(nb, padding="10")  # make a new empty tab page
        nb.add(tab, text="Sequences")  # add it with the name 'Sequences'

        ttk.Label(tab, text="Security Sequence", font=("Arial", 10, "bold")).grid(row=0, column=0, columnspan=2, pady=(0, 10))  # title inside the tab

        row = 1  # start putting buttons from row 1 (row 0 has the title)
        for text, cmd in [  # list of (button text, what the button does) - one button per item:
            ("Security Sequence 1", self.run_security_sequence),  # Security Sequence 1 button
            ("Security Sequence 2", self.run_security_sequence_2),  # Security Sequence 2 button
            ("Angular Action", self.angular_action),  # Angular Action button
            ("Angular Action New", self.angular_action_new),  # Angular Action New button
        ]:  # end of the list
            btn = ttk.Button(tab, text=text, command=cmd)  # make the button
            btn.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=2)  # place the button in its row, stretched to full width
            row += 1  # next button goes one row lower

    def create_bottle_tab(self, nb):  # builds the Bottle tab
        tab = ttk.Frame(nb, padding="10")  # make a new empty tab page
        nb.add(tab, text="Bottle")  # add it with the name 'Bottle'

        ttk.Label(tab, text="Bottle Taking Sequence", font=("Arial", 10, "bold")).grid(row=0, column=0, columnspan=2, pady=(0, 10))  # title inside the tab

        row = 1  # start putting buttons from row 1 (row 0 has the title)
        for text, cmd in [  # list of (button text, what the button does) - one button per item:
            ("Run Full Bottle Sequence", self.run_bottle_sequence),  # button: run the whole bottle sequence
            ("Go to Take Bottle", self.go_to_take_bottle),  # button: go to the take-bottle spot
            ("Retract from Bottle", self.retract_from_bottle),  # button: move back from the bottle
            ("Go to Person Bottle", self.go_to_person_bottle),  # button: bring the bottle to the person
            ("Give to Person Bottle", self.give_to_person_bottle),  # button: hand the bottle over
            ("Retract from Giving", self.retract_from_giving),  # button: move back after giving
        ]:  # end of the list
            btn = ttk.Button(tab, text=text, command=cmd)  # make the button
            btn.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=2)  # place the button in its row, stretched to full width
            row += 1  # next button goes one row lower

    def create_souvenir_tab(self, nb):  # builds the Souvenir tab
        tab = ttk.Frame(nb, padding="10")  # make a new empty tab page
        nb.add(tab, text="Souvenir")  # add it with the name 'Souvenir'

        ttk.Label(tab, text="Souvenir Taking Sequence", font=("Arial", 10, "bold")).grid(row=0, column=0, columnspan=2, pady=(0, 10))  # title inside the tab

        row = 1  # start putting buttons from row 1 (row 0 has the title)
        for text, cmd in [  # list of (button text, what the button does) - one button per item:
            ("Run Full Souvenir Sequence", self.run_souvenir_sequence),  # button: run the whole souvenir sequence
            ("Retract from Booth", self.retract_from_booth),  # button: move back from the booth
            ("Go to Person", self.go_to_person),  # button: go to the person
            ("Give Ticket", self.give_ticket),  # button: give the ticket
            ("Retract from Person", self.retract_from_person),  # button: move back from the person
            ("Go to Point", self.go_to_point),  # button: go to the pick-up point
            ("Retract from Booth Pos", self.retract_from_booth_pos),  # button: move back from the booth (position version)
            ("Go to Person Pos", self.go_to_person_pos),  # button: go to the person (position version)
            ("Give to Person Pos", self.give_to_person_pos),  # button: give to the person (position version)
            ("Retract from Giving Pos", self.retract_from_giving_pos),  # button: move back after giving (position version)
            ("Open Grip Position", self.open_grip_position),  # button: saved 'open grip' position
            ("Close Grip Position", self.close_grip_position),  # button: saved 'close grip' position
        ]:  # end of the list
            btn = ttk.Button(tab, text=text, command=cmd)  # make the button
            btn.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=2)  # place the button in its row, stretched to full width
            row += 1  # next button goes one row lower

    def create_robot_actions_tab(self, nb):  # builds the Robot Actions tab (buttons made from the robot's saved actions)
        tab = ttk.Frame(nb, padding="10")  # make a new empty tab page
        nb.add(tab, text="Robot Actions")  # add it with the name 'Robot Actions'
        tab.columnconfigure((0, 1, 2), weight=1)  # 3 columns that stretch

        ttk.Label(tab, text="Actions saved on the robot (Kinova Web App)",  # title inside the tab...
                  font=("Arial", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 10))  # ...in bold, top left
        ttk.Button(tab, text="Refresh", command=self.refresh_robot_actions).grid(row=0, column=2, sticky=tk.E, pady=(0, 10))  # Refresh button: reload the robot's actions
        self.robot_actions_frame = ttk.Frame(tab)  # empty area where the action buttons will go
        self.robot_actions_frame.grid(row=1, column=0, columnspan=3, sticky=(tk.W, tk.E))  # place it
        self.robot_actions_frame.columnconfigure((0, 1, 2), weight=1)  # 3 columns that stretch
        ttk.Label(self.robot_actions_frame, text="Connect to the robot to load its actions.").grid(row=0, column=0, sticky=tk.W)  # message shown until we're connected

    def refresh_robot_actions(self):  # the Refresh button calls this
        if not self.check_connection():  # not connected?
            return  # stop here and leave this function
        self.run_in_thread(self.load_robot_actions)  # reload the actions in the background

    # Kinds of saved actions that move the robot. The Web App can save a movement
    # as joint angles OR as a Cartesian pose (hand position), etc. - read them all.
    MOVEMENT_ACTION_TYPES = {  # kinds of saved actions that move the robot -> short name for the log
        "REACH_JOINT_ANGLES": "joint angles",  # saved as joint angles
        "REACH_POSE": "pose",  # saved as a hand position (pose)
        "EXECUTE_WAYPOINT_LIST": "waypoints",  # saved as a list of waypoints
        "PLAY_PRE_COMPUTED_TRAJECTORY": "trajectory",  # saved as a recorded trajectory
        "SEND_GRIPPER_COMMAND": "gripper",  # a gripper action
    }  # end of the list

    def read_robot_actions(self):  # asks the robot for ALL its saved movements
        """{action name: (handle, kind)} for every movement saved on the robot."""  # short description of this function
        found = {}  # empty result list
        for type_name, kind in self.MOVEMENT_ACTION_TYPES.items():  # for each kind of action...
            if not hasattr(Base_pb2, type_name):  # this Kinova version doesn't have this kind?
                continue  # skip the rest and go to the next round of the loop
            requested = Base_pb2.RequestedActionType()  # make a request
            requested.action_type = getattr(Base_pb2, type_name)  # for this kind of action
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                for a in self.base.ReadAllActions(requested).action_list:  # for each saved action of that kind...
                    if a.name and a.name not in found:  # has a name and not already found?
                        found[a.name] = (a.handle, kind)  # remember its ID and kind
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.safe_log(f"Could not read {kind} actions: {ex}")  # write the problem in the log
        return found  # give back everything found

    def run_saved_action(self, name, status_msg):  # runs any saved action by its name
        """Run any saved action by name (any type), in the background."""  # short description of this function
        if not self.check_connection():  # not connected?
            return  # stop here and leave this function
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log(f"{status_msg}...")  # log what we're doing
            speak(status_msg)  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                found = self.read_robot_actions()     # fresh: picks up just-saved actions
                if name not in found:  # the action isn't on the robot (anymore)?
                    self.log(f"Action '{name}' not found on the robot")  # write that in the log
                    speak(f"Action {name} not found")  # say it out loud
                    return  # stop here and leave this function
                handle, kind = found[name]  # get its ID and kind
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(handle)  # GO: run the saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)
                self.log(f"{status_msg} completed" if finished else f"Timeout: {status_msg}")  # log 'completed' or 'Timeout'
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error in {status_msg}: {ex}")  # log what went wrong
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    ROBOT_ACTIONS_CHECK_SECS = 5   # how often to look for actions added in the Web App

    def watch_robot_actions(self):  # keeps checking the robot for new/removed actions (every 5s)
        """While connected, quietly pick up actions added/renamed/deleted in the
        Web App - no need to restart or press Refresh."""  # (end of the description)
        while self.connected and self.base is not None:  # while connected...
            time.sleep(self.ROBOT_ACTIONS_CHECK_SECS)  # ...wait a few seconds
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                if self.connected and self.base is not None:  # still connected?
                    self.load_robot_actions(only_if_changed=True)  # reload the actions, but only if something changed
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                print(f"Robot action check failed: {ex}")   # keep watching anyway

    def load_robot_actions(self, only_if_changed=False):  # loads the robot's saved actions -> buttons + voice commands
        """Read every saved action from the robot -> buttons + voice commands.
        Returns True if the list changed."""  # (end of the description)
        global AUTO_COMMANDS  # we're going to change the global AUTO_COMMANDS list
        try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
            found = self.read_robot_actions()  # ask the robot for its actions
        except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
            if not only_if_changed:  # only complain if this wasn't a quiet background check
                self.safe_log(f"Could not read robot actions: {ex}")  # write the problem in the log
            return False  # stop and answer 'no / it failed'
        names = sorted(found)  # the action names, sorted A-Z
        if only_if_changed and names == getattr(self, "robot_action_names", None):  # background check and nothing changed?
            return False  # stop and answer 'no / it failed'
        old = set(getattr(self, "robot_action_names", None) or [])  # the names we had before
        if only_if_changed and old:  # background check and we had a list before?
            added, removed = sorted(set(names) - old), sorted(old - set(names))  # work out which actions are new and which were removed
            if added:  # any new ones?
                self.safe_log(f"New action on the robot: {', '.join(added)}")  # write them in the log
            if removed:  # any removed?
                self.safe_log(f"Action removed from the robot: {', '.join(removed)}")  # write them in the log
        self.robot_action_names = names  # save the new list
        self.robot_actions_loaded_at = time.strftime("%H:%M:%S")  # remember when we loaded it

        new_cmds = make_auto_commands(names) if AUTO_ADD_ROBOT_ACTIONS else []  # turn the action names into voice commands
        AUTO_COMMANDS = new_cmds  # save them
        self.voice_filter.refresh()  # update the AI filter with the new commands
        if getattr(self, "listener", None) and self.listener.running:  # is the fast listener running?
            self.listener.set_words(self.voice_words())  # teach it the new words too
        listing = ", ".join(f"{n} ({found[n][1]})" for n in names) or "(none)"  # make a readable list like 'Wave (pose), Zero (joint angles)'
        self.safe_log(f"Robot has {len(names)} saved actions: {listing}")  # write it in the log
        if new_cmds:  # any new voice commands?
            self.safe_log("New voice commands: " + ", ".join(f"'{c[2][0]}'" for c in new_cmds))  # list them in the log
        try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
            self.root.after(0, lambda: self.show_robot_action_buttons(names))  # update the buttons in the Robot Actions tab
        except RuntimeError:  # window is closing? then skip the buttons
            pass        # window not running (closing) - voice commands are updated anyway
        return True  # stop and answer 'yes / it worked'

    def show_robot_action_buttons(self, names):  # makes one button per saved robot action
        for w in self.robot_actions_frame.winfo_children():  # for every old button...
            w.destroy()  # ...remove it
        if not names:  # no actions?
            ttk.Label(self.robot_actions_frame, text="No saved actions found on the robot.").grid(row=0, column=0, sticky=tk.W)  # show 'No saved actions found'
            return  # stop here and leave this function
        for i, name in enumerate(names):  # for each action name...
            ttk.Button(self.robot_actions_frame, text=name,  # ...make a button with its name...
                       command=lambda n=name: self.run_saved_action(n, f"Running {n}")  # ...that runs that action when clicked...
                       ).grid(row=i // 3, column=i % 3, sticky=(tk.W, tk.E), padx=2, pady=2)  # ...placed in a grid, 3 per row

    def log(self, message):  # writes a line in the log box
        self.log_area.configure(state=tk.NORMAL)  # unlock the log box
        self.log_area.insert(tk.END, f"{time.strftime('%H:%M:%S')} - {message}\n")  # add the time + the message
        self.log_area.see(tk.END)  # scroll down to show it
        self.log_area.configure(state=tk.DISABLED)  # lock the log box again

    def check_connection(self):  # checks if we're connected to the robot
        if not self.connected or self.base is None:  # not connected?
            messagebox.showwarning("Not Connected", "Please connect to the robot first.")  # show a pop-up: 'Please connect to the robot first'
            return False  # stop and answer 'no / it failed'
        return True  # stop and answer 'yes / it worked'   

    def run_in_thread(self, target, *args):  # runs a function in the background
        threading.Thread(target=target, args=args, daemon=True).start()  # start it in a new thread (daemon = it closes with the app)

    def connect_robot(self):  # the Connect button calls this
        def _connect():  # the connecting job
            self.connect_btn.configure(state=tk.DISABLED)  # grey out Connect so you can't click it twice
            self.status_var.set("Connecting...")  # status: Connecting...
            self.log("Connecting to robot...")  # write it in the log
            speak("Connecting to robot")  # say it out loud

            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                args = utilities.parseConnectionArguments()  # get the default connection settings
                args.ip = self.ip_var.get()  # use the IP from the text box
                args.username = self.user_var.get()  # use the username from the text box
                args.password = self.pass_var.get()  # use the password from the text box

                self.device_conn = utilities.DeviceConnection.createTcpConnection(args)  # open a network connection to the robot
                self.router = self.device_conn.__enter__()  # log in and get the 'router' (the message line to the robot)
                self.base = BaseClient(self.router)  # make the tool for sending commands
                self.base_cyclic = BaseCyclicClient(self.router)  # make the tool for fast robot data
                self.connected = True  # we're connected!

                self.status_var.set("Connected")  # status: Connected
                self.log("Connected to robot successfully")  # write it in the log
                speak("Connected to robot")  # say it out loud
                self.connect_btn.configure(state=tk.DISABLED)  # keep Connect greyed out
                self.disconnect_btn.configure(state=tk.NORMAL)  # turn the Disconnect button on
                self.load_robot_actions()  # load the robot's saved actions
                self.run_in_thread(self.watch_robot_actions)  # start watching for new actions in the background
            except Exception as e:  # if something crashed, catch the error (call it 'e')
                self.status_var.set("Connection Failed")  # status: Connection Failed
                self.log(f"Connection failed: {e}")  # write the reason in the log
                speak("Connection failed")  # say it out loud
                self.connect_btn.configure(state=tk.NORMAL)  # turn Connect back on so you can try again
                self.disconnect_btn.configure(state=tk.DISABLED)  # grey out the Disconnect button

        self.run_in_thread(_connect)  # run the connecting job in the background

    def disconnect_robot(self):  # the Disconnect button calls this
        def _disconnect():  # the disconnecting job
            self.disconnect_btn.configure(state=tk.DISABLED)  # grey out the Disconnect button
            self.log("Disconnecting...")  # write it in the log
            speak("Disconnecting from robot")  # say it out loud

            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                if self.device_conn:  # have a connection?
                    self.device_conn.__exit__(None, None, None)  # close it (log out)
            except:  # if anything at all went wrong, ignore it
                pass  # do nothing (just ignore it)

            self.base = None  # forget the robot tools
            self.base_cyclic = None  # forget
            self.router = None  # forget
            self.device_conn = None  # forget
            self.connected = False  # not connected anymore
            self.status_var.set("Disconnected")  # status: Disconnected
            self.log("Disconnected")  # write it in the log
            speak("Disconnected")  # say it out loud
            self.connect_btn.configure(state=tk.NORMAL)  # turn Connect back on
            self.disconnect_btn.configure(state=tk.DISABLED)  # grey out the Disconnect button

        self.run_in_thread(_disconnect)  # run the disconnecting job in the background

    def safe_log(self, message):  # writes to the log safely from any thread
        self.root.after(0, lambda: self.log(message))  # ask the window to write it as soon as it can

    def toggle_voice_control(self):  # the Start/Stop Voice button calls this
        if self.voice_active:  # voice is on?
            self.stop_voice_control()  # turn it off
        else:  # otherwise (if the 'if' above was not true) do this
            self.start_voice_control()  # turn it on

    def start_voice_control(self):  # turns voice control on
        if self.voice_active:  # already on?
            return  # stop here and leave this function
        self.voice_active = True  # mark voice as on
        self.voice_btn.configure(text="Stop Voice")  # button now says 'Stop Voice'
        self.safe_log("Voice control started")  # write it in the log
        self.voice_thread = threading.Thread(target=self.voice_control_loop, daemon=True)  # make a background thread for listening
        self.voice_thread.start()  # start it

    def stop_voice_control(self):  # turns voice control off
        if not self.voice_active:  # already off?
            return  # stop here and leave this function
        self.voice_active = False  # mark voice as off (the loop will stop)
        if getattr(self, "listener", None):  # is there a fast listener?
            self.listener.stop()  # turn it off (closes the mic)
        self.voice_btn.configure(text="Start Voice")  # button now says 'Start Voice'
        self.safe_log("Voice control stopped")  # write it in the log

    def voice_words(self):  # every word the fast listener is allowed to hear
        """Every word the fast listener is allowed to hear."""  # short description of this function
        words = [p for c in self.voice_filter.commands for p in c[2]]  # all command phrases
        words += list(YES_WORDS) + list(NO_WORDS)  # plus yes/no words
        words += ["stop", "emergency", "halt", "freeze", "voice", "off", "please", "the", "robot"]  # plus stop words and a few common ones
        if WAKE_WORD:  # is a wake word turned on?
            words.append(WAKE_WORD)  # add the wake word
        return words  # give back the word list

    def on_heard_stop(self):  # called the instant the fast listener hears 'stop'
        """Called by the fast listener the instant it hears 'stop'."""  # short description of this function
        self.last_instant_stop = time.time()  # remember when (so it doesn't stop twice)
        self.safe_log("Heard STOP - emergency stop")  # write it in the log
        self.emergency_stop()  # STOP THE ROBOT

    def voice_control_loop(self):  # the main voice loop (runs in the background)
        # Whisper loads in the background, so voice is ready right away.
        if USE_WHISPER and _whisper["model"] is None and not _whisper["failed"]:  # Whisper turned on but not loaded yet?
            self.safe_log(f"Loading Whisper ({WHISPER_MODEL}) in the background...")  # write it in the log
            def _load():  # small job that loads Whisper
                ok = get_whisper() is not None  # load it; True if it worked
                self.safe_log("Whisper ready (second opinion)" if ok else "Whisper not available")  # write the result in the log
            threading.Thread(target=_load, daemon=True).start()  # load it in the background so voice starts right away

        if USE_FAST_LISTENER:  # use the fast always-on listener?
            if not hasattr(self, "listener"):  # no listener made yet?
                self.listener = FastListener(on_stop=self.on_heard_stop, log=self.safe_log)  # make it (and tell it what to do when it hears 'stop')
            if self.listener.available():  # Vosk installed and model found?
                try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                    self.listener.start(self.voice_words())  # turn it on with our word list
                    self.safe_log("Fast listener on (Vosk, always listening) - AI voice filter on")  # write it in the log
                    self.fast_voice_loop()  # start the fast voice loop (stays here until voice is turned off)
                    return  # stop here and leave this function
                except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                    self.safe_log(f"Fast listener failed ({ex}) - using the slower listener")  # fast listener broke -> say so and use the slower one
            else:  # otherwise (if the 'if' above was not true) do this
                self.safe_log("Fast listener not available (vosk / model missing) - using the slower listener")  # Vosk missing -> say so and use the slower one

        self.safe_log("AI voice filter on")  # write it in the log
        while self.voice_active:  # SLOW listener loop: keep going while voice is on
            self.wait_until_quiet()  # wait until the robot stops talking
            alternatives = listen_alternatives()  # record one sentence and get the guesses
            if not self.voice_active:  # voice was turned off meanwhile?
                break  # jump out of the loop
            if not alternatives:  # heard nothing?
                continue  # skip the rest and go to the next round of the loop
            shown = alternatives[0]  # the best guess
            if len(alternatives) > 1:  # more than one guess?
                shown += "   (or: " + " | ".join(alternatives[1:3]) + ")"  # also show the next 2 guesses
            self.safe_log(f"Heard: {shown}")  # write what was heard in the log
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                self.handle_voice_command(alternatives)  # handle the command
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                # Show the problem and keep listening, instead of voice dying silently.
                self.safe_log(f"Voice error: {type(ex).__name__}: {ex}")  # something crashed -> write it in the log, keep listening
            time.sleep(0.3)  # small pause before listening again

    def fast_voice_loop(self):  # FAST listener loop
        while self.voice_active:  # keep going while voice is on
            if speaking_now.is_set():  # is the robot talking?
                self.wait_until_quiet()  # wait until the robot stops talking
                self.listener.flush()          # drop anything heard while it talked
            utt = self.listener.next_utterance(timeout=0.3)  # get the next finished sentence (wait max 0.3s)
            if utt is None or not self.voice_active:  # nothing yet, or voice turned off?
                continue  # skip the rest and go to the next round of the loop
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                alternatives = self.understand(*utt)  # work out what was said (Vosk, maybe + Whisper)
                if alternatives:  # got something?
                    self.handle_voice_command(alternatives)  # handle the command
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.safe_log(f"Voice error: {type(ex).__name__}: {ex}")  # something crashed -> write it in the log, keep listening

    def understand(self, text, conf, pcm):  # decides if Vosk's answer is good enough, or asks Whisper too
        """Vosk's instant answer if it's sure; otherwise ask Whisper too."""  # short description of this function
        t0 = time.time()  # start a stopwatch
        alternatives = [text] if text else []  # Vosk's text as the first guess
        if WAKE_WORD:  # is a wake word turned on?
            alternatives = self.strip_wake_word(alternatives)  # remove the wake word (or drop the sentence if it's missing)
        sure = False  # not sure yet
        if alternatives:  # Vosk heard something?
            kind, _ = self.voice_filter.decide(alternatives)  # ask the AI filter what it thinks
            sure = (kind == "run" and conf >= VOSK_CONFIDENT)  # sure = filter says run AND Vosk is 80%+ confident
        source = f"vosk {conf:.0%}"  # note for the log: where the text came from
        if not sure and _whisper["model"] is not None:  # not sure and Whisper is loaded?
            w = whisper_text_from_pcm(pcm)          # second opinion (~1 s)
            if WAKE_WORD:  # is a wake word turned on?
                w = (self.strip_wake_word([w]) or [""])[0]  # remove the wake word from Whisper's text too
            if w:  # Whisper heard something?
                alternatives = [w] + [a for a in alternatives if a != w]  # put Whisper's text first, Vosk's after it
                source += " + whisper"  # note that Whisper was used
        if not alternatives:  # nothing at all?
            return []  # give back an empty list (nothing found)
        shown = alternatives[0] + (f"   (or: {alternatives[1]})" if len(alternatives) > 1 else "")  # text for the log: best guess (and second guess)
        self.safe_log(f"Heard: {shown}   [{source}, {time.time() - t0:.2f}s]")  # write it in the log with the time it took
        return alternatives  # give back the guesses

    @staticmethod  # this function doesn't need 'self' (it doesn't use the window's data)
    def strip_wake_word(alternatives):  # removes the wake word, e.g. 'robot close grip' -> 'close grip'
        """'robot close grip' -> 'close grip'; sentences without the wake word are dropped."""  # short description of this function
        out = []  # result list
        for a in alternatives:  # for each guess...
            words = a.lower().split()  # ...split into words
            if words and words[0] == WAKE_WORD:  # first word is the wake word?
                rest = " ".join(words[1:])  # keep the rest
                if rest:  # something left?
                    out.append(rest)  # add it
        return out  # give back the result

    @staticmethod  # this function doesn't need 'self' (it doesn't use the window's data)
    def wait_until_quiet():  # waits until the robot stops talking
        """Don't listen while the robot is talking (that's how echoes start)."""  # short description of this function
        while speaking_now.is_set():  # while the robot is talking...
            time.sleep(0.05)  # ...wait a tiny bit
        time.sleep(0.15)  # then a little extra pause

    def handle_voice_command(self, command):  # handles one heard command: ignore, ask, or run
        """command: one transcript, or a list of guesses (best first)."""  # short description of this function
        alternatives = [command] if isinstance(command, str) else list(command)  # make sure it's a list of guesses
        alternatives = [a.lower() for a in alternatives if a]  # lowercase, drop empty ones

        kind, value = self.voice_filter.decide(alternatives)  # ask the AI filter
        if kind == "unknown" and self.connected and self.base is not None:  # unknown command but we're connected?
            # Maybe it was JUST saved in the Web App: check the robot right now.
            if self.load_robot_actions(only_if_changed=True):  # check the robot for just-added actions; if something changed...
                kind, value = self.voice_filter.decide(alternatives)  # ...ask the filter again
        if self.voice_filter.explain:  # has an explanation?
            self.safe_log(f"AI filter: {self.voice_filter.explain}")  # write it in the log

        if kind == "ignore":  # filter says ignore?
            self.safe_log(f"Filtered out ({value})")  # write why in the log
            return  # stop here and leave this function
        if kind == "unknown":  # filter doesn't know the command?
            self.safe_log(f"Unknown command: '{value}' - not in the code or saved on the robot")  # write it in the log
            known = getattr(self, "robot_action_names", None)  # the robot actions we know
            if known is None:  # never loaded?
                self.safe_log("   Robot actions not loaded yet - click Connect, or Refresh in the Robot Actions tab")  # tell how to load them
            else:  # otherwise (if the 'if' above was not true) do this
                self.safe_log(f"   Robot actions loaded at {self.robot_actions_loaded_at}: {', '.join(known) or '(none)'}")  # show which actions we know
                self.safe_log("   Saved a new one in the Web App after that? Click Refresh in the Robot Actions tab")  # hint: click Refresh
            speak(f"I don't know the command {value}")  # say 'I don't know the command ...'
            return  # stop here and leave this function
        if kind == "confirm":  # filter wants to ask first?
            if not self.confirm_voice_command(value):  # ask 'Did you mean...?'; if not confirmed...
                return  # stop here and leave this function
        self.run_voice_command(value)  # run the command

    def hear_answer(self):  # listens for your yes/no answer
        """One reply to 'did you mean...?': 'yes', 'no', 'stop' or None."""  # short description of this function
        fast = getattr(self, "listener", None)  # the fast listener (if any)
        if fast and fast.running:  # is it running?
            utt = fast.next_utterance(timeout=6)  # wait up to 6 seconds for your answer
            if utt is None:  # no answer?
                return None  # give back nothing
            text, _conf, pcm = utt  # unpack: text, confidence, audio
            answer = self.voice_filter.answer_of([text]) if text else None  # read yes/no from Vosk's text
            if answer is None and _whisper["model"] is not None:  # didn't understand and Whisper is loaded?
                w = whisper_text_from_pcm(pcm)        # e.g. "iya" / "tidak"
                answer = self.voice_filter.answer_of([w]) if w else None  # read yes/no from Whisper's text (e.g. 'iya')
            self.safe_log(f"Answer heard: '{text}' -> {answer or 'not understood'}")  # write the answer in the log
            return answer  # give back the answer
        return self.voice_filter.answer_of(listen_alternatives(timeout=5, phrase_time_limit=3))  # slow listener: record and read yes/no

    def confirm_voice_command(self, cmd_id):  # asks 'Did you mean ...?' and waits for yes/no
        """Ask 'Did you mean ...?' and wait for yes / no."""  # short description of this function
        self.safe_log(f"AI filter guess: '{label_of(cmd_id)}' - asking to confirm")  # write it in the log
        speak(f"Did you mean {label_of(cmd_id)}? Say yes or no.")  # ask out loud
        for _ in range(2):  # try up to 2 times
            self.wait_until_quiet()  # wait until the robot stops talking
            if getattr(self, "listener", None) and self.listener.running:  # fast listener running?
                self.listener.flush()  # throw away the robot's own question from the mic
            answer = self.hear_answer()  # listen for the answer
            if answer == "stop":  # said stop?
                self.run_voice_command("emergency_stop")  # EMERGENCY STOP
                return False  # stop and answer 'no / it failed'
            if answer == "yes":  # said yes?
                self.safe_log("Confirmed")  # write it in the log
                return True  # stop and answer 'yes / it worked'
            if answer == "no":  # said no?
                break  # jump out of the loop
        self.safe_log("Cancelled")  # write 'Cancelled' in the log
        speak("Cancelled")  # say 'Cancelled'
        return False  # stop and answer 'no / it failed'

    def run_voice_command(self, cmd_id):  # actually runs a command
        cid, method, _phrases, say, _moves = self.voice_filter.by_id[cmd_id]  # look up the command: id, function, phrases, what to say, moves?

        if cid == "emergency_stop" and time.time() - getattr(self, "last_instant_stop", 0) < 3:  # stop, but the fast listener already stopped the robot in the last 3s?
            return      # the fast listener already stopped the robot the moment it heard "stop"

        # The same command heard twice in a row (or its echo): only do it once.
        last_id, last_time = self.last_voice_cmd  # the last command and when
        if cid == last_id and cid != "emergency_stop" and time.time() - last_time < REPEAT_COOLDOWN:  # same command again within 2 seconds (and not stop)?
            self.safe_log(f"Filtered out (repeat of '{label_of(cid)}')")  # write it in the log
            return  # stop here and leave this function
        self.last_voice_cmd = (cid, time.time())  # remember this command and the time

        self.safe_log(f"Voice command: {label_of(cid)}")  # write the command in the log
        if cid == "voice_off":  # turn voice off?
            speak(say)  # say it
            self.stop_voice_control()  # turn voice off
            return  # stop here and leave this function
        if cid == "status":  # status?
            current = "connected" if self.connected else "disconnected"  # connected or not?
            speak(f"Robot is currently {current}")  # say it
            return  # stop here and leave this function
        if cid == "emergency_stop":  # emergency stop?
            self.emergency_stop()      # stop first, talk after
            return  # stop here and leave this function
        if method.startswith("auto:"):  # a saved robot action (from the Web App)?
            # A movement saved in the Kinova Web App: run it by its name.
            self.run_saved_action(method[5:], say)  # run it by its name
            return  # stop here and leave this function
        # Move straight away - the movement itself announces what it's doing.
        getattr(self, method)()  # run the command's function (e.g. move_home) - it announces itself

    def check_for_end_or_abort(self, e):  # makes a small function that listens to the robot's updates
        def check(notification, e=e):  # the listener
            evt = Base_pb2.ActionEvent.Name(notification.action_event)  # what happened (e.g. ACTION_END)
            self.log(f"Event: {evt}")  # write it in the log
            if notification.action_event in (Base_pb2.ACTION_END, Base_pb2.ACTION_ABORT):  # finished or cancelled?
                e.set()  # flip the 'done' flag
        return check  # give back the listener

    # ===================== POSITION MOVEMENTS =====================

    def move_home(self):  # button / voice command function for this movement
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Moving to Home position...")  # write in the log that we're moving
            speak("Moving to Home position")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Home":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Home action not found")  # write in the log that the robot doesn't have it
                    speak("Home action not found")  # say it out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Home position reached")  # write in the log that it arrived
                    speak("Home position reached")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout reaching Home")  # write in the log that it took too long
                    speak("Timeout reaching Home position")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error moving to Home position")  # say that something went wrong
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def move_retract(self):  # button / voice command function for this movement
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Moving to Retract position...")  # write in the log that we're moving
            speak("Moving to Retract position")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Retract":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Retract action not found")  # write in the log that the robot doesn't have it
                    speak("Retract action not found")  # say it out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Retract position reached")  # write in the log that it arrived
                    speak("Retract position reached")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout reaching Retract")  # write in the log that it took too long
                    speak("Timeout reaching Retract position")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error moving to Retract position")  # say that something went wrong
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def move_zero(self):  # button / voice command function for this movement
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Moving to Zero position...")  # write in the log that we're moving
            speak("Moving to Zero position")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Zero":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Zero action not found")  # write in the log that the robot doesn't have it
                    speak("Zero action not found")  # say it out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Zero position reached")  # write in the log that it arrived
                    speak("Zero position reached")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout reaching Zero")  # write in the log that it took too long
                    speak("Timeout reaching Zero position")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error moving to Zero position")  # say that something went wrong
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def move_packaging(self):  # button / voice command function for this movement
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Moving to Packaging position...")  # write in the log that we're moving
            speak("Moving to Packaging position")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Packaging":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Packaging action not found")  # write in the log that the robot doesn't have it
                    speak("Packaging action not found")  # say it out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Packaging position reached")  # write in the log that it arrived
                    speak("Packaging position reached")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout reaching Packaging")  # write in the log that it took too long
                    speak("Timeout reaching Packaging position")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error moving to Packaging position")  # say that something went wrong
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    # ===================== GRIPPER =====================

    def gripper_open(self):  # opens the gripper
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Opening gripper...")  # write in the log what we're doing
            speak("Opening gripper")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                gripper_command = Base_pb2.GripperCommand()  # make an empty gripper command
                finger = gripper_command.gripper.finger.add()  # add a finger to the command (the gripper's fingers move together)
                gripper_command.mode = Base_pb2.GRIPPER_SPEED  # control the gripper by speed (how fast the fingers move)
                finger.value = 1.0  # finger speed: positive = open, 1.0 = full speed (was 0.1 = 10% speed)
                self.base.SendGripperCommand(gripper_command)  # send the gripper command to the robot
                gripper_request = Base_pb2.GripperRequest()  # make a request to read the gripper
                gripper_request.mode = Base_pb2.GRIPPER_POSITION  # ask for the finger position
                while True:  # repeat forever
                    gripper_measure = self.base.GetMeasuredGripperMovement(gripper_request)  # read the gripper's position
                    if len(gripper_measure.finger):  # got a reading?
                        if gripper_measure.finger[0].value < 0.85:  # less than 0.85 (not fully open yet)? keep waiting
                            break  # jump out of the loop
                    else:  # otherwise (if the 'if' above was not true) do this
                        break  # jump out of the loop
                self.log("Gripper opened")  # write it in the log
                speak("Gripper opened")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error opening gripper")  # say that something went wrong
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def gripper_close(self):  # closes the gripper
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Closing gripper...")  # write in the log what we're doing
            speak("Closing gripper")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                gripper_command = Base_pb2.GripperCommand()  # make an empty gripper command
                finger = gripper_command.gripper.finger.add()  # add a finger to the command (the gripper's fingers move together)
                gripper_command.mode = Base_pb2.GRIPPER_SPEED  # control the gripper by speed (how fast the fingers move)
                finger.value = -1.0  # finger speed: negative = close
                self.base.SendGripperCommand(gripper_command)  # send the gripper command to the robot
                gripper_request = Base_pb2.GripperRequest()  # make a request to read the gripper
                gripper_request.mode = Base_pb2.GRIPPER_SPEED  # ask for the finger speed
                while True:  # repeat forever
                    gripper_measure = self.base.GetMeasuredGripperMovement(gripper_request)  # read the gripper's speed
                    if len(gripper_measure.finger):  # got a reading?
                        if gripper_measure.finger[0].value == 0.0:  # speed is 0 = fingers stopped (closed on something)
                            break  # jump out of the loop
                    else:  # otherwise (if the 'if' above was not true) do this
                        break  # jump out of the loop
                self.log("Gripper closed")  # write it in the log
                speak("Gripper closed")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error closing gripper")  # say that something went wrong
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def open_grip_position(self):  # button / voice command function for this movement
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Moving to Open Grip position...")  # write in the log that we're moving
            speak("Moving to Open Grip position")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Open Grip":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Open Grip action not found")  # write in the log that the robot doesn't have it
                    speak("Open Grip action not found")  # say it out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Open Grip position reached")  # write in the log that it arrived
                    speak("Open Grip position reached")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout")  # write 'Timeout' in the log (the robot took too long)
                    speak("Timeout reaching Open Grip position")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error")  # say 'Error' out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def close_grip_position(self):  # button / voice command function for this movement
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Moving to Close Grip position...")  # write in the log that we're moving
            speak("Moving to Close Grip position")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Close Grip":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Close Grip action not found")  # write in the log that the robot doesn't have it
                    speak("Close Grip action not found")  # say it out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Close Grip position reached")  # write in the log that it arrived
                    speak("Close Grip position reached")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout")  # write 'Timeout' in the log (the robot took too long)
                    speak("Timeout reaching Close Grip position")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error")  # say 'Error' out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    # ===================== ANGULAR ACTIONS =====================

    def populateAngularPose(self, jointPose, durationFactor):  # makes one 'stop point' for a movement path from 6 joint angles
        waypoint = Base_pb2.AngularWaypoint()  # make an empty stop point
        waypoint.angles.extend(jointPose)  # put the 6 joint angles in it
        waypoint.duration = durationFactor * 10.7  # how long to take to get there
        return waypoint  # give it back

    def angular_action(self):  # runs the old angular action (moves the joints through set angles)
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Executing angular action...")  # write in the log what we're doing
            speak("Executing angular action")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                jointPoses = tuple(tuple())  # empty list of joint poses
                product = self.base.GetProductConfiguration()  # ask the robot which model it is
                if product.model in (Base_pb2.ProductConfiguration__pb2.MODEL_ID_L53, Base_pb2.ProductConfiguration__pb2.MODEL_ID_L31):  # is it a Gen3 Lite (L31) or Gen3 (L53)?
                    if product.model == Base_pb2.ProductConfiguration__pb2.MODEL_ID_L31:  # is it a Gen3 Lite?
                        dof = self.base.GetActuatorCount()  # ask how many joints it has
                        if dof.count == 6:  # 6 joints?
                            jointPoses = (  # the joint angles to move through (in degrees):
                                (0, 0, 0, 0, 0, 0),  # pose 1: all joints at 0
                                (102.547, 326.338, 99.578, 272.01, 43.837, 357.994),  # pose 2: these 6 angles
                            )  # end of the list of settings above

                waypoints = Base_pb2.WaypointList()  # make an empty path
                waypoints.duration = 0.0  # no fixed total time
                waypoints.use_optimal_blending = False  # don't smooth the corners

                for i, jp in enumerate(jointPoses):  # for each pose...
                    wp = waypoints.waypoints.add()  # ...add a stop point to the path
                    wp.name = f"waypoint_{i}"  # give it a name (waypoint_0, waypoint_1, ...)
                    durationFactor = 6 if i in (4, 5) else 1  # how slow this point should be
                    wp.angular_waypoint.CopyFrom(self.populateAngularPose(jp, durationFactor))  # fill in the angles

                result = self.base.ValidateWaypointList(waypoints)  # ask the robot to check if the path is possible
                if len(result.trajectory_error_report.trajectory_error_elements) == 0:  # no problems found?
                    e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                    h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                    self.base.ExecuteWaypointTrajectory(waypoints)  # GO: move along the path
                    self.log("Reaching angular pose trajectory...")  # write it in the log
                    finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                    self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                    if finished:  # did the robot finish the move in time?
                        self.log("Angular movement completed")  # write it in the log
                        speak("Angular movement completed")  # say it out loud
                    else:  # otherwise (if the 'if' above was not true) do this
                        self.log("Timeout")  # write 'Timeout' in the log (the robot took too long)
                        speak("Timeout on angular movement")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Trajectory validation failed")  # write it in the log
                    speak("Trajectory validation failed")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error in angular action")  # say that something went wrong
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def angular_action_new(self):  # runs the NEW angular action (different angles)
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Executing new angular action...")  # write in the log what we're doing
            speak("Executing new angular action")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                jointPoses = tuple(tuple())  # empty list of joint poses
                product = self.base.GetProductConfiguration()  # ask the robot which model it is
                if product.model in (Base_pb2.ProductConfiguration__pb2.MODEL_ID_L53, Base_pb2.ProductConfiguration__pb2.MODEL_ID_L31):  # is it a Gen3 Lite (L31) or Gen3 (L53)?
                    if product.model == Base_pb2.ProductConfiguration__pb2.MODEL_ID_L31:  # is it a Gen3 Lite?
                        dof = self.base.GetActuatorCount()  # ask how many joints it has
                        if dof.count == 6:  # 6 joints?
                            jointPoses = (  # the joint angles to move through (in degrees):
                                (283.83, 0.429, 131.887, 272.024, 52.494, 357.995),  # pose 1
                                (281.509, 319.008, 77.424, 272.016, 34.923, 356.025),  # pose 2
                            )  # end of the list of settings above

                waypoints = Base_pb2.WaypointList()  # make an empty path
                waypoints.duration = 0.0  # no fixed total time
                waypoints.use_optimal_blending = False  # don't smooth the corners

                for i, jp in enumerate(jointPoses):  # for each pose...
                    wp = waypoints.waypoints.add()  # ...add a stop point to the path
                    wp.name = f"waypoint_{i}"  # give it a name
                    durationFactor = 5 if i in (4, 5) else 1  # how slow this point should be
                    wp.angular_waypoint.CopyFrom(self.populateAngularPose(jp, durationFactor))  # fill in the angles

                result = self.base.ValidateWaypointList(waypoints)  # ask the robot to check if the path is possible
                if len(result.trajectory_error_report.trajectory_error_elements) == 0:  # no problems found?
                    e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                    h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                    self.base.ExecuteWaypointTrajectory(waypoints)  # GO: move along the path
                    self.log("Reaching angular pose trajectory new...")  # write it in the log
                    finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                    self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                    if finished:  # did the robot finish the move in time?
                        self.log("New angular movement completed")  # write it in the log
                        speak("New angular movement completed")  # say it out loud
                    else:  # otherwise (if the 'if' above was not true) do this
                        self.log("Timeout")  # write 'Timeout' in the log (the robot took too long)
                        speak("Timeout on new angular movement")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Trajectory validation failed")  # write it in the log
                    speak("Trajectory validation failed")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error in new angular action")  # say that something went wrong
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    # ===================== BOTTLE SEQUENCE =====================

    def go_to_take_bottle(self):  # go to the spot where the bottle is
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Going to take bottle position...")  # write in the log what we're doing
            speak("Going to take bottle position")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Going to take bottle":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Action not found")  # write in the log that the robot doesn't have this saved action
                    speak("Going to take bottle action not found")  # say it out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Reached take bottle position")  # write it in the log
                    speak("Reached take bottle position")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout")  # write 'Timeout' in the log (the robot took too long)
                    speak("Timeout reaching take bottle position")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error")  # say 'Error' out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def retract_from_bottle(self):  # move back from the bottle
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Retracting from bottle position...")  # write in the log what we're doing
            speak("Retracting from bottle")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Retract from Bottle":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Action not found")  # write in the log that the robot doesn't have this saved action
                    speak("Retract from bottle action not found")  # say it out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Retracted from bottle")  # write it in the log
                    speak("Retracted from bottle")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout")  # write 'Timeout' in the log (the robot took too long)
                    speak("Timeout retracting from bottle")  # say it out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error")  # say 'Error' out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def go_to_person_bottle(self):  # bring the bottle to the person
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Going to person bottle position...")  # write in the log what we're doing
            speak("Going to person for bottle")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Going to Person Bottle":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Action not found")  # write in the log that the robot doesn't have this saved action
                    speak("Action not found")  # say 'Action not found' out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Reached person bottle position")  # write it in the log
                    speak("Reached person for bottle")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout")  # write 'Timeout' in the log (the robot took too long)
                    speak("Timeout")  # say 'Timeout' out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error")  # say 'Error' out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def give_to_person_bottle(self):  # hand the bottle to the person
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Giving bottle to person...")  # write in the log what we're doing
            speak("Giving bottle to person")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Giving to Person Bottle":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Action not found")  # write in the log that the robot doesn't have this saved action
                    speak("Action not found")  # say 'Action not found' out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Bottle given to person")  # write it in the log
                    speak("Bottle given to person")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout")  # write 'Timeout' in the log (the robot took too long)
                    speak("Timeout")  # say 'Timeout' out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error")  # say 'Error' out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def retract_from_giving(self):  # move back after giving
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Retracting from giving position...")  # write in the log what we're doing
            speak("Retracting from giving position")  # say it out loud
            try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

                action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
                action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
                action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
                action_handle = None  # nothing found yet
                for action in action_list.action_list:  # go through every saved action one by one
                    if action.name == "Retract from Giving":  # is this the saved action we want (exact name)?
                        action_handle = action.handle  # found it! remember its ID so we can run it
                if action_handle is None:  # didn't find an action with that name on the robot?
                    self.log("Action not found")  # write in the log that the robot doesn't have this saved action
                    speak("Action not found")  # say 'Action not found' out loud
                    return  # stop here and leave this function

                e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
                h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
                self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
                finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
                self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

                if finished:  # did the robot finish the move in time?
                    self.log("Retracted from giving")  # write it in the log
                    speak("Retracted from giving")  # say it out loud
                else:  # otherwise (if the 'if' above was not true) do this
                    self.log("Timeout")  # write 'Timeout' in the log (the robot took too long)
                    speak("Timeout")  # say 'Timeout' out loud
            except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
                self.log(f"Error: {ex}")  # write the error into the log box so we can see what went wrong
                speak("Error")  # say 'Error' out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def run_bottle_sequence(self):  # the whole bottle sequence, step by step
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Running full bottle sequence...")  # write in the log what we're doing
            speak("Starting bottle sequence")  # say it out loud

            self.gripper_open_simple()  # open the gripper
            time.sleep(1)  # wait 1 second
            self.execute_named_action("Going to take bottle", "Going to take bottle")  # step: go to the bottle
            self.gripper_close_simple()  # close the gripper
            time.sleep(1)  # wait 1 second
            self.execute_named_action("Retract from Bottle", "Retracting from bottle")  # step: move back with the bottle
            self.execute_named_action("Going to Person Bottle", "Going to person")  # step: go to the person
            self.execute_named_action("Giving to Person Bottle", "Giving bottle")  # step: hand it over
            time.sleep(3)  # wait 3 seconds for the person to take it
            self.gripper_open_simple()  # open the gripper
            time.sleep(1)  # wait 1 second
            self.gripper_close_simple()  # close the gripper
            self.execute_named_action("Going to Person Bottle", "Going back")  # step: go back
            time.sleep(2)  # wait 2 seconds
            self.execute_named_action("Retract", "Retracting")  # step: retract (fold back)

            self.log("Bottle sequence complete")  # write it in the log
            speak("Bottle sequence complete")  # say it out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def gripper_open_simple(self):  # opens the gripper (quick version, no waiting)
        try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
            gripper_command = Base_pb2.GripperCommand()  # make an empty gripper command
            finger = gripper_command.gripper.finger.add()  # add a finger to the command (the gripper's fingers move together)
            gripper_command.mode = Base_pb2.GRIPPER_SPEED  # control the gripper by speed (how fast the fingers move)
            finger.value = 1.0  # finger speed: positive = open, 1.0 = full speed (was 0.1 = 10% speed)
            self.base.SendGripperCommand(gripper_command)  # send the gripper command to the robot
        except:  # if anything at all went wrong, ignore it
            pass  # do nothing (just ignore it)

    def gripper_close_simple(self):  # closes the gripper (quick version, no waiting)
        try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
            gripper_command = Base_pb2.GripperCommand()  # make an empty gripper command
            finger = gripper_command.gripper.finger.add()  # add a finger to the command (the gripper's fingers move together)
            gripper_command.mode = Base_pb2.GRIPPER_SPEED  # control the gripper by speed (how fast the fingers move)
            finger.value = -1.0  # finger speed: negative = close
            self.base.SendGripperCommand(gripper_command)  # send the gripper command to the robot
        except:  # if anything at all went wrong, ignore it
            pass  # do nothing (just ignore it)

    def execute_named_action(self, action_name, status_msg):  # runs a saved action by name and waits until it's done
        try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
            base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
            base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
            self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode

            action_type = Base_pb2.RequestedActionType()  # make a request saying which kind of saved actions we want
            action_type.action_type = Base_pb2.REACH_JOINT_ANGLES  # we want the 'joint angles' kind of saved actions
            action_list = self.base.ReadAllActions(action_type)  # ask the robot for its list of saved actions (from the Kinova Web App)
            action_handle = None  # nothing found yet
            for action in action_list.action_list:  # go through every saved action one by one
                if action.name == action_name:  # is this the saved action we want?
                    action_handle = action.handle  # found it! remember its ID so we can run it
            if action_handle is None:  # didn't find an action with that name on the robot?
                self.log(f"Action '{action_name}' not found")  # write it in the log
                speak(f"Action {action_name} not found")  # say it out loud
                return False  # stop and answer 'no / it failed'

            e = threading.Event()  # a little flag that flips to 'done' when the robot finishes moving
            h = self.base.OnNotificationActionTopic(self.check_for_end_or_abort(e), Base_pb2.NotificationOptions())  # ask the robot to tell us when the move finishes or gets cancelled
            self.base.ExecuteActionFromReference(action_handle)  # GO: tell the robot to run that saved action
            finished = e.wait(TIMEOUT_DURATION)  # wait until the robot says 'done' (or give up after the timeout); True = it finished
            self.base.Unsubscribe(h)  # stop listening to the robot's updates (we're done with this move)

            if finished:  # did the robot finish the move in time?
                self.log(f"{status_msg} completed")  # write 'completed' in the log
            else:  # otherwise (if the 'if' above was not true) do this
                self.log(f"Timeout: {status_msg}")  # write 'Timeout' in the log
            return finished  # give back True if it finished
        except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
            self.log(f"Error in {status_msg}: {ex}")  # write the problem in the log
            return False  # stop and answer 'no / it failed'

    # ===================== SOUVENIR / TICKET SEQUENCE =====================

    def retract_from_booth(self):  # button: move back from the booth
        self.execute_named_action_wrapper("Retract from Booth", "Retracting from booth")  # run the saved action 'Retract from Booth'

    def go_to_person(self):  # button / voice: go to the person
        self.execute_named_action_wrapper("Going to Person", "Going to person")  # run the saved action 'Going to Person'

    def give_ticket(self):  # button / voice: give the ticket
        self.execute_named_action_wrapper("Giving to Person", "Giving to person")  # run the saved action 'Giving to Person'

    def retract_from_person(self):  # button / voice: move back from the person
        self.execute_named_action_wrapper("Retract from Person", "Retracting from person")  # run the saved action 'Retract from Person'

    def go_to_point(self):  # button: go to the pick-up point
        self.execute_named_action_wrapper("Going to Point", "Going to point")  # run the saved action 'Going to Point'

    def retract_from_booth_pos(self):  # button: move back from the booth
        self.execute_named_action_wrapper("Retract from Booth", "Retracting from booth position")  # run the saved action 'Retract from Booth'

    def go_to_person_pos(self):  # button: go to the person
        self.execute_named_action_wrapper("Going to Person", "Going to person position")  # run the saved action 'Going to Person'

    def give_to_person_pos(self):  # button: give to the person
        self.execute_named_action_wrapper("Giving to Person", "Giving to person position")  # run the saved action 'Giving to Person'

    def retract_from_giving_pos(self):  # button: move back after giving
        self.execute_named_action_wrapper("Retract from Giving", "Retracting from giving position")  # run the saved action 'Retract from Giving'

    def execute_named_action_wrapper(self, action_name, status_msg):  # runs a saved action in the background (for buttons)
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log(f"{status_msg}...")  # write it in the log
            speak(status_msg)  # say it out loud
            self.execute_named_action(action_name, status_msg)  # run the action and wait
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def run_souvenir_sequence(self):  # the whole souvenir sequence, step by step
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Running full souvenir sequence...")  # write in the log what we're doing
            speak("Starting souvenir sequence")  # say it out loud

            self.execute_named_action("Retract", "Retracting")  # step: retract first
            self.execute_named_action("Going to Point", "Going to point")  # step: go to the souvenir
            self.gripper_open_simple()  # open the gripper
            self.gripper_close_simple()  # close the gripper
            self.execute_named_action("Retract from Booth", "Retracting from booth")  # step: move back from the booth
            self.execute_named_action("Going to Person", "Going to person")  # step: go to the person
            self.execute_named_action("Giving to Person", "Giving souvenir")  # step: hand it over
            time.sleep(3)  # wait 3 seconds
            self.gripper_open_simple()  # open the gripper
            self.gripper_close_simple()  # close the gripper
            self.execute_named_action("Retract from Giving", "Retracting from giving")  # step: move back
            time.sleep(2)  # wait 2 seconds
            self.execute_named_action("Retract", "Final retract")  # step: final retract

            self.log("Souvenir sequence complete")  # write it in the log
            speak("Souvenir sequence complete")  # say it out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    # ===================== SECURITY SEQUENCES =====================

    def run_security_sequence(self):  # security sequence 1, step by step
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Running Security Sequence 1...")  # write in the log what we're doing
            speak("Starting security sequence 1")  # say it out loud
            self.move_zero()  # step: go to zero
            self.gripper_open()  # open the gripper
            self.angular_action()  # step: angular action
            self.gripper_close()  # close the gripper
            self.angular_action_new()  # step: new angular action
            time.sleep(1)  # wait 1 second
            self.gripper_open()  # open the gripper
            time.sleep(4)  # wait 4 seconds
            self.move_retract()  # step: retract
            self.log("Security Sequence 1 complete")  # write it in the log
            speak("Security sequence 1 complete")  # say it out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    def run_security_sequence_2(self):  # security sequence 2, step by step
        if not self.check_connection(): return  # not connected to the robot? show a warning and stop here
        def task():  # the actual job, packed into a small function so it can run in the background
            self.log("Running Security Sequence 2...")  # write in the log what we're doing
            speak("Starting security sequence 2")  # say it out loud
            self.move_home()  # step: go home
            self.gripper_close()  # close the gripper
            self.gripper_open()  # open the gripper
            self.angular_action()  # step: angular action
            self.gripper_close()  # close the gripper
            self.angular_action_new()  # step: new angular action
            time.sleep(1)  # wait 1 second
            self.gripper_open()  # open the gripper
            time.sleep(4)  # wait 4 seconds
            self.move_retract()  # step: retract
            self.log("Security Sequence 2 complete")  # write it in the log
            speak("Security sequence 2 complete")  # say it out loud
        self.run_in_thread(task)  # run the task in the background so the window doesn't freeze while the robot moves

    # ===================== EMERGENCY STOP =====================

    def emergency_stop(self):  # EMERGENCY STOP: stops the robot right now
        self.log("EMERGENCY STOP triggered!")  # write it in the log
        speak("Emergency stop")  # say it out loud
        try:  # try the stuff below; if anything crashes, jump to the 'except' part instead of dying
            if self.base:  # connected to the robot?
                base_servo_mode = Base_pb2.ServoingModeInformation()  # make an empty 'control mode' message for the robot
                base_servo_mode.servoing_mode = Base_pb2.SINGLE_LEVEL_SERVOING  # pick the normal mode where the robot runs one action at a time
                self.base.SetServoingMode(base_servo_mode)  # tell the robot to switch to that control mode
                self.base.Stop()  # STOP!
                self.log("Robot stopped")  # write it in the log
                speak("Robot stopped")  # say it out loud
        except Exception as ex:  # if something above crashed, catch the error (call it 'ex') so the app keeps running
            self.log(f"Stop error: {ex}")  # write it in the log


if __name__ == "__main__":  # this part only runs when you start this file directly
    root = tk.Tk()  # make the window
    app = KinovaGUI(root)  # build the app inside it
    root.mainloop()  # show the window and keep it running until you close it
