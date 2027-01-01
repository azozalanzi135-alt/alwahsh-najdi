
import os
import io
import wave
import math
import asyncio
import logging
from collections import defaultdict

import discord
import requests
import miniaudio
import voice_recv_dave

from discord.ext import commands, voice_recv

# تفعيل إصلاح استقبال DAVE
voice_recv_dave.install()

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

# =========================================================
# LOGGING
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

log = logging.getLogger("ALWAHSH")

# =========================================================
# CHECK ENVIRONMENT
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
        "متغيرات البيئة الناقصة: " + ", ".join(missing)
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
- ردودك طبيعية ومختصرة ولا تكرر نفسك.
- إذا صار فيه مجال افتح موضوع جديد.
- تنتقد الألعاب والشركات بقوة وبأسلوب كوميدي.
- إذا سألك أحد تلعب لعبة كذا؟ انتقد اللعبة واطقطق عليه.
- لا تجعل كل محادثة عن الألعاب.
- لا تدّع أنك إنسان حقيقي.
- لا تسب الأعضاء أو أهلهم ولا تستخدم تهديدًا أو عنصرية.

الألقاب:
- PlayStation أو Sony: بلايزقيشن.
- Xbox: زقبوكس.
- Apple: التفاحة اللعينة.
- Rockstar: روكستار اللعينة.

استخدم الألقاب في سياقها الطبيعي.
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

    response = requests.post(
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

    response.raise_for_status()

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
# ELEVENLABS SPEECH TO TEXT
# =========================================================

def transcribe_audio(pcm_data):
    wav_buffer = io.BytesIO()

    with wave.open(wav_buffer, "wb") as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(SAMPLE_WIDTH)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(pcm_data)

    wav_buffer.seek(0)

    response = requests.post(
        "https://api.elevenlabs.io/v1/speech-to-text",
        headers={
            "xi-api-key": ELEVENLABS_API_KEY,
        },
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

    response.raise_for_status()

    return response.json().get("text", "").strip()

# =========================================================
# ELEVENLABS TEXT TO SPEECH
# =========================================================

def generate_voice(text):
    url = (
        "https://api.elevenlabs.io/v1/text-to-speech/"
        f"{ELEVENLABS_VOICE_ID}"
        "?output_format=mp3_44100_128"
    )

    response = requests.post(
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

    response.raise_for_status()

    if not response.content:
        raise RuntimeError("ElevenLabs رجّع صوتًا فارغًا.")

    return response.content

# =========================================================
# DECODE MP3 WITHOUT FFMPEG
# =========================================================

def decode_mp3_to_pcm(mp3_data):
    decoded = miniaudio.decode(
        mp3_data,
        output_format=miniaudio.SampleFormat.SIGNED16,
        nchannels=2,
        sample_rate=48000,
    )

    pcm_data = decoded.samples.tobytes()

    if not pcm_data:
        raise RuntimeError("فشل تحويل MP3 إلى PCM.")

    return pcm_data

# =========================================================
# TEXT CHAT
# =========================================================

@bot.event
async def on_message(message):
    if message.guild is None:
        return

    if bot.user and message.author.id == bot.user.id:
        return

    channel_id = message.channel.id

    if isinstance(message.channel, discord.Thread):
        channel_id = message.channel.parent_id

    if channel_id not in ALLOWED_CHANNELS:
        return

    content = (message.content or "").strip()

    if not content:
        return

    if content.startswith("!"):
        if not message.author.bot:
            await bot.process_commands(message)
        return

    if channel_id == ARENA_CHANNEL:
        if message.author.bot:
            if (
                arena_bot_replies[message.guild.id]
                >= MAX_ARENA_BOT_REPLIES
            ):
                return

            arena_bot_replies[message.guild.id] += 1
        else:
            arena_bot_replies[message.guild.id] = 0
    elif message.author.bot:
        return

    try:
        async with message.channel.typing():
            answer = await asyncio.to_thread(
                ask_gemini,
                channel_id,
                message.author.display_name,
                content,
            )

        await message.reply(
            answer[:1900],
            mention_author=False,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    except requests.HTTPError:
        log.exception("Gemini HTTP error")

        await message.reply(
            "يا جماعة جيميناي شكله أخذ إجازة شوي.",
            mention_author=False,
        )

    except Exception:
        log.exception("Text response error")

        await message.reply(
            "لحظة يا جماعة، علّق مخي شوي.",
            mention_author=False,
        )

# =========================================================
# AUDIO SINK
# =========================================================

class NajdiSink(voice_recv.AudioSink):

    def __init__(self, loop, queue):
        super().__init__()
        self.loop = loop
        self.queue = queue

    def wants_opus(self):
        return False

    def write(self, user, data):
        if user is None or user.bot:
            return

        pcm = getattr(data, "pcm", None)

        if not pcm:
            return

        item = (
            user.id,
            user.display_name,
            bytes(pcm),
        )

        def safe_put():
            try:
                self.queue.put_nowait(item)
            except asyncio.QueueFull:
                pass

        try:
            self.loop.call_soon_threadsafe(safe_put)
        except RuntimeError:
            pass

    def cleanup(self):
        pass

# =========================================================
# AUDIO HELPERS
# =========================================================

def get_rms(pcm):
    usable = pcm[:len(pcm) - (len(pcm) % 2)]

    if not usable:
        return 0

    samples = memoryview(usable).cast("h")

    if len(samples) == 0:
        return 0

    return math.sqrt(
        sum(int(sample) ** 2 for sample in samples) / len(samples)
    )


def audio_duration(pcm):
    bytes_per_second = SAMPLE_RATE * CHANNELS * SAMPLE_WIDTH
    return len(pcm) / bytes_per_second

# =========================================================
# PLAY VOICE WITHOUT FFMPEG
# =========================================================

async def play_voice(guild_id, mp3_data):
    voice_client = discord.utils.get(
        bot.voice_clients,
        guild__id=guild_id,
    )

    if not voice_client or not voice_client.is_connected():
        return

    if not discord.opus.is_loaded():
        raise RuntimeError(
            "libopus غير متوفر في بيئة التشغيل."
        )

    lock = voice_locks.setdefault(
        guild_id,
        asyncio.Lock(),
    )

    async with lock:
        if voice_client.is_playing():
            return

        pcm_data = await asyncio.to_thread(
            decode_mp3_to_pcm,
            mp3_data,
        )

        source = discord.PCMAudio(
            io.BytesIO(pcm_data)
        )

        loop = asyncio.get_running_loop()
        finished = asyncio.Event()

        def after_play(error):
            if error:
                log.error(
                    "Discord playback error: %s",
                    error,
                )

            loop.call_soon_threadsafe(finished.set)

        voice_client.play(
            source,
            after=after_play,
        )

        try:
            await asyncio.wait_for(
                finished.wait(),
                timeout=90,
            )
        except asyncio.TimeoutError:
            voice_client.stop()
            log.warning("Audio playback timed out.")

# =========================================================
# PROCESS SPOKEN MESSAGE
# =========================================================

async def handle_voice(guild_id, user_name, pcm_data):
    if audio_duration(pcm_data) < MIN_SPEECH_SECONDS:
        return

    try:
        transcript = await asyncio.to_thread(
            transcribe_audio,
            pcm_data,
        )

        if not transcript:
            return

        log.info(
            "VOICE %s: %s",
            user_name,
            transcript,
        )

        conversation_key = -guild_id

        answer = await asyncio.to_thread(
            ask_gemini,
            conversation_key,
            user_name,
            transcript,
        )

        log.info("NAJDI VOICE: %s", answer)

        mp3_data = await asyncio.to_thread(
            generate_voice,
            answer,
        )

        await play_voice(
            guild_id,
            mp3_data,
        )

    except requests.HTTPError:
        log.exception("Voice API HTTP error")

    except Exception:
        log.exception("Voice processing error")

# =========================================================
# AUDIO WORKER
# =========================================================

async def audio_worker(guild_id, queue):
    buffers = {}
    last_voice = {}

    loop = asyncio.get_running_loop()

    while True:
        try:
            user_id, user_name, pcm = await asyncio.wait_for(
                queue.get(),
                timeout=0.2,
            )

            energy = get_rms(pcm)

            if user_id not in buffers:
                if energy < VOICE_THRESHOLD:
                    continue

                buffers[user_id] = {
                    "name": user_name,
                    "audio": bytearray(),
                }

            buffers[user_id]["audio"].extend(pcm)

            if energy >= VOICE_THRESHOLD:
                last_voice[user_id] = loop.time()

        except asyncio.TimeoutError:
            pass

        now = loop.time()

        for user_id in list(buffers.keys()):
            audio = buffers[user_id]["audio"]

            duration = audio_duration(audio)

            silence = now - last_voice.get(
                user_id,
                now,
            )

            if (
                silence >= SILENCE_SECONDS
                or duration >= MAX_SPEECH_SECONDS
            ):
                user_name = buffers[user_id]["name"]
                pcm_data = bytes(audio)

                del buffers[user_id]
                last_voice.pop(user_id, None)

                if audio_duration(pcm_data) >= MIN_SPEECH_SECONDS:
                    asyncio.create_task(
                        handle_voice(
                            guild_id,
                            user_name,
                            pcm_data,
                        )
                    )

# =========================================================
# JOIN VOICE
# =========================================================

@bot.command(name="ادخل")
async def join_voice(ctx):
    if ctx.guild is None:
        return

    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.reply(
            "ادخل روم صوتي أول يا طويل العمر."
        )
        return

    channel = ctx.author.voice.channel

    try:
        old_client = discord.utils.get(
            bot.voice_clients,
            guild__id=ctx.guild.id,
        )

        if old_client:
            if (
                old_client.is_connected()
                and old_client.channel.id == channel.id
            ):
                await ctx.reply(
                    "أنا معكم بالروم يا بعدي."
                )
                return

            await old_client.disconnect(force=True)

        voice_client = await channel.connect(
            cls=voice_recv.VoiceRecvClient,
            self_deaf=False,
        )

        queue = asyncio.Queue(maxsize=1000)
        voice_queues[ctx.guild.id] = queue

        sink = NajdiSink(
            asyncio.get_running_loop(),
            queue,
        )

        await voice_recv_dave.listen(
            voice_client,
            sink,
        )

        old_worker = voice_workers.get(ctx.guild.id)

        if old_worker and not old_worker.done():
            old_worker.cancel()

        voice_workers[ctx.guild.id] = asyncio.create_task(
            audio_worker(
                ctx.guild.id,
                queue,
            )
        )

        await ctx.reply(
            "آآآه يا سلام! وصلت يا جماعة، سولفوا وأنا أسمعكم."
        )

        log.info(
            "Joined voice channel: %s",
            channel.name,
        )

    except Exception:
        log.exception("JOIN VOICE ERROR")

        await ctx.reply(
            "ما قدرت أدخل المكالمة. راجع سجل التشغيل."
        )

# =========================================================
# LEAVE VOICE
# =========================================================

@bot.command(name="اطلع")
async def leave_voice(ctx):
    if ctx.guild is None:
        return

    guild_id = ctx.guild.id

    worker = voice_workers.pop(guild_id, None)

    if worker:
        worker.cancel()

    voice_queues.pop(guild_id, None)

    voice_client = discord.utils.get(
        bot.voice_clients,
        guild__id=guild_id,
    )

    if not voice_client:
        await ctx.reply(
            "أنا مب داخل أي مكالمة."
        )
        return

    try:
        if voice_client.is_listening():
            voice_client.stop_listening()

        if voice_client.is_playing():
            voice_client.stop()

        await voice_client.disconnect(force=True)

        await ctx.reply(
            "أبشر، طلعت. لا تنسون الوحش."
        )

    except Exception:
        log.exception("LEAVE VOICE ERROR")

        await ctx.reply(
            "صار خطأ وأنا أطلع من المكالمة."
        )

# =========================================================
# STATUS
# =========================================================

@bot.command(name="حالة")
async def status(ctx):
    if ctx.guild is None:
        return

    voice_client = discord.utils.get(
        bot.voice_clients,
        guild__id=ctx.guild.id,
    )

    if voice_client and voice_client.is_connected():
        await ctx.reply(
            f"أنا داخل المكالمة في {voice_client.channel.name}."
        )
    else:
        await ctx.reply(
            "أنا حالياً خارج المكالمات."
        )

# =========================================================
# EVENTS
# =========================================================

@bot.event
async def on_ready():
    log.info("Logged in as %s", bot.user)
    log.info("ALWAHSH NAJDI is ONLINE")

    log.info(
        "Opus loaded: %s",
        discord.opus.is_loaded(),
    )


@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        return

    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.reply("ناقصك شيء في الأمر.")
        return

    log.exception("COMMAND ERROR", exc_info=error)

    try:
        await ctx.reply(
            "صار خطأ في الأمر، راجع سجل التشغيل."
        )
    except Exception:
        pass

# =========================================================
# START
# =========================================================

bot.run(DISCORD_TOKEN)
