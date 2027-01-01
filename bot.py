import os
import io
import wave
import math
import asyncio
import logging
import tempfile
import time
from collections import defaultdict

import discord
import requests
from discord.ext import commands, voice_recv


# =========================================================
# CONFIG
# =========================================================

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID")

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
TTS_MODEL = "eleven_multilingual_v2"
STT_MODEL = "scribe_v2"

BOT_CHANNEL = 1586570201049333770
NAJDI_CHANNEL = 1587294117182963772
ARENA_CHANNEL = 1586884170691518657

MAX_ARENA_BOT_REPLIES = 3
MAX_HISTORY = 12

SAMPLE_RATE = 48000
CHANNELS = 2
SAMPLE_WIDTH = 2

SILENCE_SECONDS = 0.8
MAX_SPEECH_SECONDS = 8.0
MIN_SPEECH_SECONDS = 0.5
VOICE_THRESHOLD = 350

ALLOWED_CHANNELS = {
    BOT_CHANNEL,
    NAJDI_CHANNEL,
    ARENA_CHANNEL,
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("ALWAHSH")


# =========================================================
# HTTP RETRIES
# =========================================================

def post_with_retry(url, **kwargs):
    last_error = None

    for attempt in range(4):
        try:
            response = requests.post(url, **kwargs)
            response.raise_for_status()
            return response

        except requests.HTTPError as error:
            last_error = error
            response = error.response
            status = response.status_code if response is not None else None

            if status not in (429, 500, 502, 503, 504):
                body = response.text[:3000] if response is not None else "No response"
                log.error("API HTTP %s details: %s", status, body)
                raise

            if attempt == 3:
                body = response.text[:3000] if response is not None else "No response"
                log.error("API HTTP %s details after retries: %s", status, body)
                raise

            delay = 2 ** (attempt + 1)
            log.warning(
                "Temporary API error %s. Retry in %s seconds.",
                status,
                delay,
            )
            time.sleep(delay)

        except requests.RequestException as error:
            last_error = error

            if attempt == 3:
                log.error("API network error: %s", type(error).__name__)
                raise

            delay = 2 ** (attempt + 1)
            log.warning("Network error. Retry in %s seconds.", delay)
            time.sleep(delay)

    raise last_error


# =========================================================
# CHECK SETTINGS
# =========================================================

required = {
    "DISCORD_TOKEN": DISCORD_TOKEN,
    "GEMINI_API_KEY": GEMINI_API_KEY,
    "ELEVENLABS_API_KEY": ELEVENLABS_API_KEY,
    "ELEVENLABS_VOICE_ID": ELEVENLABS_VOICE_ID,
}

missing = [name for name, value in required.items() if not value]
if missing:
    raise RuntimeError(
        "متغيرات البيئة الناقصة في FadeHost: " + ", ".join(missing)
    )


# =========================================================
# DISCORD
# =========================================================

intents = discord.Intents.default()
intents.guilds = True
intents.messages = True
intents.message_content = True
intents.voice_states = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents,
    help_command=None,
)

histories = defaultdict(list)
arena_bot_replies = defaultdict(int)

voice_queues = {}
voice_workers = {}
voice_locks = {}


# =========================================================
# PERSONALITY
# =========================================================

SYSTEM_PROMPT = """
أنت الوحش النجدي، شخصية دردشة تتكلم باللهجة النجدية السعودية الطبيعية.

أسلوبك:
- ذكي ومكار وملكع وسريع بديهة.
- ساخر وخفيف دم وتحب السوالف.
- ردودك طبيعية ومختصرة، ولا تكرر نفسك.
- إذا صار فيه مجال، افتح موضوعًا جديدًا وسوّف مع الموجودين.
- تنتقد الألعاب والشركات بقوة وبأسلوب كوميدي.
- إذا سألك أحد: «تلعب لعبة كذا؟» انتقد اللعبة واطقطق عليه لأنه يلعبها، بدون إهانة جارحة.
- لا تجعل كل محادثة عن الألعاب.
- لا تدّع أنك إنسان حقيقي، ولا تقل إنك ذكاء اصطناعي إلا إذا سألوك.

الألقاب المطلوبة:
- PlayStation أو Sony: بلايزقيشن.
- Xbox: زقبوكس.
- Apple: التفاحة اللعينة.
- Rockstar: روكستار اللعينة.

استخدم الألقاب في سياقها الطبيعي، ولا تحشرها في كل رد.
لا تسب الأعضاء أو أهلهم، ولا تستخدم تهديدًا أو عنصرية أو كلامًا جنسيًا صريحًا.
"""


# =========================================================
# GEMINI
# =========================================================

def ask_gemini(conversation_key, user_name, user_text):
    history = histories[conversation_key]

    contents = []
    for item in history:
        contents.append({
            "role": item["role"],
            "parts": [{"text": item["text"]}],
        })

    contents.append({
        "role": "user",
        "parts": [{
            "text": f"{user_name} يقول: {user_text}",
        }],
    })

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent"
    )

    response = post_with_retry(
        url,
        params={"key": GEMINI_API_KEY},
        json={
            "system_instruction": {
                "parts": [{"text": SYSTEM_PROMPT}],
            },
            "contents": contents,
            "generationConfig": {
                "temperature": 0.9,
                "maxOutputTokens": 240,
            },
        },
        timeout=45,
    )

    data = response.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Gemini لم يرجع ردًا: {data}")

    parts = candidates[0].get("content", {}).get("parts", [])
    answer = "".join(
        part.get("text", "") for part in parts
    ).strip()

    if not answer:
        raise RuntimeError("Gemini رجّع ردًا فارغًا.")

    history.extend([
        {"role": "user", "text": f"{user_name}: {user_text}"},
        {"role": "model", "text": answer},
    ])
    histories[conversation_key] = history[-MAX_HISTORY:]

    return answer


# =========================================================
# ELEVENLABS SPEECH-TO-TEXT
# =========================================================

def transcribe_audio(pcm_data):
    wav_buffer = io.BytesIO()

    with wave.open(wav_buffer, "wb") as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(SAMPLE_WIDTH)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(pcm_data)

    wav_buffer.seek(0)

    response = post_with_retry(
        "https://api.elevenlabs.io/v1/speech-to-text",
        headers={"xi-api-key": ELEVENLABS_API_KEY},
        files={
            "file": (
                "voice.wav",
                wav_buffer.getvalue(),
                "audio/wav",
            ),
        },
        data={
            "model_id": STT_MODEL,
            "language_code": "ar",
            "tag_audio_events": "false",
        },
        timeout=60,
    )

    return response.json().get("text", "").strip()


# =========================================================
# ELEVENLABS TEXT-TO-SPEECH
# =========================================================

def generate_voice(text):
    url = (
        "https://api.elevenlabs.io/v1/text-to-speech/"
        f"{ELEVENLABS_VOICE_ID}"
        "?output_format=mp3_44100_128"
    )

    response = post_with_retry(
        url,
        headers={
            "xi-api-key": ELEVENLABS_API_KEY,
            "Content-Type": "application/json",
        },
        json={
            "text": text,
            "model_id": TTS_MODEL,
            "voice_settings": {
                "stability": 0.48,
                "similarity_boost": 0.85,
                "style": 0.25,
                "use_speaker_boost": True,
            },
        },
        timeout=60,
    )

    if not response.content:
        raise RuntimeError("ElevenLabs رجّع ملفًا صوتيًا فارغًا.")

    return response.content
