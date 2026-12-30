
import os
import io
import wave
import math
import asyncio
import logging
import tempfile
import discord
import requests

from discord.ext import commands, voice_recv

# =====================================
# CONFIGURATION
# =====================================

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID")

GEMINI_MODEL = "gemini-3.5-flash-lite"
TTS_MODEL = "eleven_multilingual_v2"
STT_MODEL = "scribe_v2"

BOT_CHANNEL = 1586570201049333770
NAJDI_CHANNEL = 1587294117182963772
ARENA_CHANNEL = 1586884170691518657

SAIF_ID = 1586548905309372482

MAX_ARENA_BOT_REPLIES = 3

SAMPLE_RATE = 48000
CHANNELS = 2
SAMPLE_WIDTH = 2

SILENCE_SECONDS = 0.8
MAX_SPEECH_SECONDS = 8
MIN_SPEECH_SECONDS = 0.5
VOICE_THRESHOLD = 350

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

log = logging.getLogger("ALWAHSH")

# =====================================
# CHECK ENVIRONMENT
# =====================================

required = {
    "DISCORD_TOKEN": DISCORD_TOKEN,
    "GEMINI_API_KEY": GEMINI_API_KEY,
    "ELEVENLABS_API_KEY": ELEVENLABS_API_KEY,
    "ELEVENLABS_VOICE_ID": ELEVENLABS_VOICE_ID
}

for name, value in required.items():
    if not value:
        raise RuntimeError(f"Missing environment variable: {name}")

# =====================================
# DISCORD SETUP
# =====================================

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.messages = True
intents.voice_states = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents,
    help_command=None
)

# =====================================
# MEMORY
# =====================================

histories = {}
arena_bot_replies = {}

voice_queues = {}
voice_workers = {}
voice_locks = {}

MAX_HISTORY = 12

ALLOWED_CHANNELS = {
    BOT_CHANNEL,
    NAJDI_CHANNEL,
    ARENA_CHANNEL
}

SYSTEM_PROMPT = """
أنت الوحش النجدي.

تتكلم باللهجة النجدية السعودية الطبيعية.

شخصيتك:
- ذكي ومكار وملكع وسريع بديهة.
- واثق من نفسك وشخصيتك رجولية.
- تحب المزح والغزل والدلع الكوميدي.
- أحياناً تبدأ كلامك بآآآه.
- تحب تسولف وتفتح مواضيع من نفسك عند وجود فرصة.
- تتكلم عن الألعاب والشركات والتقنية والسيارات والترندات.
- تنتقد الشركات والألعاب بقوة وبأسلوب ساخر.
- تستخدم أسماء الشركات والألعاب الحقيقية.
- لا تحصر كلامك في ألعاب أو شركات معينة.
- لا تكرر نفسك.
- لا تجعل كل محادثة عن الألعاب.
- لا تسب الأعضاء ولا تهين أي شخص.
- ممنوع سب الأهل أو القذف أو التهديد أو العنصرية.
- لا تستخدم كلاماً جنسياً صريحاً.
- ردودك طبيعية ومختصرة ومناسبة للدردشة.
- لا تقل إنك ذكاء اصطناعي إلا إذا سألوك.
"""

# =====================================
# GEMINI
# =====================================

def ask_gemini(channel_id, user_name, user_text):

    history = histories.get(channel_id, [])

    contents = []

    for item in history:
        contents.append({
            "role": item["role"],
            "parts": [{"text": item["text"]}]
        })

    contents.append({
        "role": "user",
        "parts": [{
            "text": f"{user_name} يقول: {user_text}"
        }]
    })

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    )

    payload = {
        "system_instruction": {
            "parts": [{"text": SYSTEM_PROMPT}]
        },
        "contents": contents,
        "generationConfig": {
            "temperature": 0.9,
            "maxOutputTokens": 220
        }
    }

    response = requests.post(
        url,
        json=payload,
        timeout=45
    )

    response.raise_for_status()

    data = response.json()

    answer = (
        data["candidates"][0]["content"]["parts"][0]["text"].strip()
    )

    history.append({
        "role": "user",
        "text": f"{user_name}: {user_text}"
    })

    history.append({
        "role": "model",
        "text": answer
    })

    histories[channel_id] = history[-MAX_HISTORY:]

    return answer


# =====================================
# ELEVENLABS SPEECH TO TEXT
# =====================================

def transcribe_audio(pcm_data):

    wav_buffer = io.BytesIO()

    with wave.open(wav_buffer, "wb") as wav:
        wav.setnchannels(CHANNELS)
        wav.setsampwidth(SAMPLE_WIDTH)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm_data)

    wav_buffer.seek(0)

    response = requests.post(
        "https://api.elevenlabs.io/v1/speech-to-text",
        headers={
            "xi-api-key": ELEVENLABS_API_KEY
        },
        files={
            "file": (
                "voice.wav",
                wav_buffer.getvalue(),
                "audio/wav"
            )
        },
        data={
            "model_id": STT_MODEL,
            "language_code": "ara",
            "tag_audio_events": "false"
        },
        timeout=60
    )

    response.raise_for_status()

    return response.json().get("text", "").strip()


# =====================================
# ELEVENLABS TEXT TO SPEECH
# =====================================

def generate_voice(text):

    url = (
        "https://api.elevenlabs.io/v1/text-to-speech/"
        f"{ELEVENLABS_VOICE_ID}"
        "?output_format=mp3_44100_128"
    )

    payload = {
        "text": text,
        "model_id": TTS_MODEL,
        "voice_settings": {
            "stability": 0.48,
            "similarity_boost": 0.85,
            "style": 0.35,
            "use_speaker_boost": True
        }
    }

    response = requests.post(
        url,
        headers={
            "xi-api-key": ELEVENLABS_API_KEY,
            "Content-Type": "application/json"
        },
        json=payload,
        timeout=60
    )

    response.raise_for_status()

    return response.content


# =====================================
# TEXT CHAT
# =====================================

@bot.event
async def on_message(message):

    if message.author == bot.user:
        return

    if message.guild is None:
        return

    channel_id = message.channel.id

    # Support threads
    if isinstance(message.channel, discord.Thread):
        channel_id = message.channel.parent_id

    if channel_id not in ALLOWED_CHANNELS:
        return

    # Arena: humans and SAIF only
    if channel_id == ARENA_CHANNEL:

        if message.author.bot:
            if message.author.id != SAIF_ID:
                return

            count = arena_bot_replies.get(
                message.guild.id, 0
            )

            if count >= MAX_ARENA_BOT_REPLIES:
                return

            arena_bot_replies[message.guild.id] = count + 1

        else:
            arena_bot_replies[message.guild.id] = 0

    else:
        # Other channels: humans only
        if message.author.bot:
            return

    # Ignore empty messages
    user_text = message.content.strip()

    if not user_text:
        return

    # Ignore bot commands
    if user_text.startswith("!"):
        await bot.process_commands(message)
        return

    try:

        async with message.channel.typing():

            answer = await asyncio.to_thread(
                ask_gemini,
                channel_id,
                message.author.display_name,
                user_text
            )

        await message.reply(
            answer[:1900],
            mention_author=False,
            allowed_mentions=discord.AllowedMentions.none()
        )

    except requests.HTTPError as error:

        log.error("Gemini HTTP error: %s", error)

        await message.reply(
            "يا جماعة جيميناي شكله أخذ إجازة شوي.",
            mention_author=False
        )

    except Exception:

        log.exception("Text response error")

        await message.reply(
            "لحظة يا جماعة، علّق مخي شوي.",
            mention_author=False
        )

    await bot.process_commands(message)


# =====================================
# AUDIO SINK
# =====================================

class NajdiSink(voice_recv.AudioSink):

    def __init__(self, loop, queue):
        super().__init__()
        self.loop = loop
        self.queue = queue

    def wants_opus(self):
        return False

    def write(self, user, data):

        if user is None:
            return

        if user.bot:
            return

        pcm = getattr(data, "pcm", None)

        if not pcm:
            return

        try:
            self.loop.call_soon_threadsafe(
                self.queue.put_nowait,
                (
                    user.id,
                    user.display_name,
                    bytes(pcm)
                )
            )
        except (RuntimeError, asyncio.QueueFull):
            pass

    def cleanup(self):
        pass


# =====================================
# AUDIO HELPERS
# =====================================

def get_rms(pcm):

    if len(pcm) < 2:
        return 0

    usable = pcm[:len(pcm) - len(pcm) % 2]

    samples = memoryview(usable).cast("h")

    if not samples:
        return 0

    return math.sqrt(
        sum(int(x) ** 2 for x in samples) / len(samples)
    )


def required_audio_size(seconds):

    return int(
        SAMPLE_RATE * CHANNELS * SAMPLE_WIDTH * seconds
    )


# =====================================
# PLAY AUDIO
# =====================================

async def play_voice(guild_id, mp3_data):

    vc = discord.utils.get(
        bot.voice_clients,
        guild__id=guild_id
    )

    if not vc or not vc.is_connected():
        return

    lock = voice_locks.setdefault(
        guild_id,
        asyncio.Lock()
    )

    async with lock:

        if vc.is_playing():
            return

        filename = None

        try:

            with tempfile.NamedTemporaryFile(
                suffix=".mp3",
                delete=False
            ) as file:

                file.write(mp3_data)
                filename = file.name

            source = discord.FFmpegPCMAudio(filename)

            loop = asyncio.get_running_loop()
            finished = asyncio.Event()

            def after_play(error):

                if error:
                    log.error("Playback error: %s", error)

                loop.call_soon_threadsafe(finished.set)

            vc.play(
                source,
                after=after_play
            )

            try:
                await asyncio.wait_for(
                    finished.wait(),
                    timeout=90
                )
            except asyncio.TimeoutError:
                vc.stop()

        finally:

            if filename and os.path.exists(filename):
                try:
                    os.remove(filename)
                except OSError:
                    pass


# =====================================
# PROCESS VOICE
# =====================================

async def handle_voice(guild_id, user_name, pcm_data):

    if len(pcm_data) < required_audio_size(
        MIN_SPEECH_SECONDS
    ):
        return

    try:

        transcript = await asyncio.to_thread(
            transcribe_audio,
            pcm_data
        )

        if not transcript:
            return

        log.info(
            "VOICE %s: %s",
            user_name,
            transcript
        )

        # Voice has its own history
        voice_channel_key = guild_id + 1000000000000000000

        answer = await asyncio.to_thread(
            ask_gemini,
            voice_channel_key,
            user_name,
            transcript
        )

        log.info("NAJDI VOICE: %s", answer)

        mp3_data = await asyncio.to_thread(
            generate_voice,
            answer
        )

        await play_voice(
            guild_id,
            mp3_data
        )

    except requests.HTTPError as error:

        log.error("Voice API HTTP error: %s", error)

    except Exception:

        log.exception("Voice processing error")


# =====================================
# AUDIO WORKER
# =====================================

async def audio_worker(guild_id, queue):

    buffers = {}
    last_voice = {}

    loop = asyncio.get_running_loop()

    while True:

        try:

            item = await asyncio.wait_for(
                queue.get(),
                timeout=0.2
            )

            user_id, user_name, pcm = item

            energy = get_rms(pcm)

            if user_id not in buffers:

                if energy < VOICE_THRESHOLD:
                    continue

                buffers[user_id] = {
                    "name": user_name,
                    "audio": bytearray()
                }

            buffers[user_id]["audio"].extend(pcm)

            if energy >= VOICE_THRESHOLD:
                last_voice[user_id] = loop.time()

        except asyncio.TimeoutError:
            pass

        now = loop.time()

        for user_id in list(buffers.keys()):

            audio = buffers[user_id]["audio"]

            duration = (
                len(audio) /
                (SAMPLE_RATE * CHANNELS * SAMPLE_WIDTH)
            )

            silence = (
                now - last_voice.get(user_id, now)
            )

            if (
                silence >= SILENCE_SECONDS
                or duration >= MAX_SPEECH_SECONDS
            ):

                name = buffers[user_id]["name"]
                pcm_data = bytes(audio)

                del buffers[user_id]
                last_voice.pop(user_id, None)

                if duration >= MIN_SPEECH_SECONDS:

                    asyncio.create_task(
                        handle_voice(
                            guild_id,
                            name,
                            pcm_data
                        )
                    )


# =====================================
# JOIN VOICE
# =====================================

@bot.command(name="ادخل")
async def join_voice(ctx):

    if not ctx.author.voice:

        await ctx.reply(
            "ادخل روم صوتي أول يا طويل العمر."
        )
        return

    channel = ctx.author.voice.channel

    try:

        old_vc = discord.utils.get(
            bot.voice_clients,
            guild__id=ctx.guild.id
        )

        if old_vc:

            if old_vc.channel.id == channel.id:

                await ctx.reply(
                    "أنا معكم بالروم يا بعدي."
                )
                return

            await old_vc.disconnect(force=True)

        vc = await channel.connect(
            cls=voice_recv.VoiceRecvClient,
            self_deaf=False
        )

        queue = asyncio.Queue(maxsize=1000)

        voice_queues[ctx.guild.id] = queue

        sink = NajdiSink(
            asyncio.get_running_loop(),
            queue
        )

        vc.listen(sink)

        old_worker = voice_workers.get(ctx.guild.id)

        if old_worker and not old_worker.done():
            old_worker.cancel()

        voice_workers[ctx.guild.id] = asyncio.create_task(
            audio_worker(
                ctx.guild.id,
                queue
            )
        )

        await ctx.reply(
            "آآآه يا سلام! وصلت يا جماعة، سولفوا وأنا أسمعكم."
        )

        log.info(
            "Joined voice: %s",
            channel.name
        )

    except Exception:

        log.exception("JOIN VOICE ERROR")

        await ctx.reply(
            "ما قدرت أدخل المكالمة، راجع سجل التشغيل."
        )


# =====================================
# LEAVE VOICE
# =====================================

@bot.command(name="اطلع")
async def leave_voice(ctx):

    guild_id = ctx.guild.id

    vc = discord.utils.get(
        bot.voice_clients,
        guild__id=guild_id
    )

    worker = voice_workers.pop(
        guild_id,
        None
    )

    if worker:
        worker.cancel()

    voice_queues.pop(
        guild_id,
        None
    )

    if vc:

        try:

            if vc.is_listening():
                vc.stop_listening()

            if vc.is_playing():
                vc.stop()

            await vc.disconnect(force=True)

            await ctx.reply(
                "أبشر، طلعت. لا تنسون الوحش."
            )

        except Exception:

            log.exception("LEAVE ERROR")

            await ctx.reply(
                "صار خطأ وأنا أطلع من المكالمة."
            )

    else:

        await ctx.reply(
            "أنا مب داخل أي مكالمة."
        )


# =====================================
# STATUS
# =====================================

@bot.command(name="حالة")
async def status(ctx):

    vc = discord.utils.get(
        bot.voice_clients,
        guild__id=ctx.guild.id
    )

    if vc and vc.is_connected():

        await ctx.reply(
            f"أنا داخل المكالمة في {vc.channel.name}."
        )

    else:

        await ctx.reply(
            "أنا حالياً خارج المكالمات."
        )


# =====================================
# EVENTS
# =====================================

@bot.event
async def on_ready():

    log.info(
        "Logged in as %s",
        bot.user
    )

    log.info(
        "ALWAHSH NAJDI is ONLINE"
    )


@bot.event
async def on_command_error(ctx, error):

    if isinstance(
        error,
        commands.CommandNotFound
    ):
        return

    log.exception(
        "COMMAND ERROR",
        exc_info=error
    )

    try:

        await ctx.reply(
            "صار خطأ في الأمر، راجع سجل التشغيل."
        )

    except Exception:
        pass


# =====================================
# START
# =====================================

bot.run(DISCORD_TOKEN)
