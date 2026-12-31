import os
import io
import wave
import math
import asyncio
import logging
import tempfile
from collections import defaultdict

import discord
import requests
from discord.ext import commands, voice_recv


# ==================================================
# SETTINGS
# ==================================================

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID")

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)

ELEVENLABS_STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"

TTS_MODEL = "eleven_multilingual_v2"
STT_MODEL = "scribe_v2"

BOT_CHANNEL = 1586570201049333770
NAJDI_CHANNEL = 1587294117182963772
ARENA_CHANNEL = 1586884170691518657

ALLOWED_CHANNELS = {
    BOT_CHANNEL,
    NAJDI_CHANNEL,
    ARENA_CHANNEL,
}

MAX_ARENA_BOT_REPLIES = 3
MAX_HISTORY = 12

SAMPLE_RATE = 48000
CHANNELS = 2
SAMPLE_WIDTH = 2

SILENCE_SECONDS = 0.8
MAX_SPEECH_SECONDS = 8
MIN_SPEECH_SECONDS = 0.5
VOICE_THRESHOLD = 350

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

log = logging.getLogger("ALWAHSH")


# ==================================================
# CHECK ENVIRONMENT
# ==================================================

required_variables = {
    "DISCORD_TOKEN": DISCORD_TOKEN,
    "GEMINI_API_KEY": GEMINI_API_KEY,
    "ELEVENLABS_API_KEY": ELEVENLABS_API_KEY,
    "ELEVENLABS_VOICE_ID": ELEVENLABS_VOICE_ID,
}

missing_variables = [
    name for name, value in required_variables.items()
    if not value
]

if missing_variables:
    raise RuntimeError(
        "Missing environment variables: "
        + ", ".join(missing_variables)
    )


# ==================================================
# DISCORD BOT
# ==================================================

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
voice_segments = {}


# ==================================================
# PERSONALITY
# ==================================================

SYSTEM_PROMPT = """
أنت الوحش النجدي، شخصية تتكلم باللهجة النجدية السعودية.

شخصيتك:
- ذكي ومكار وسريع البديهة.
- ساخر وخفيف دم وتحب الطقطقة.
- ردودك طبيعية ومختصرة.
- تتكلم كأنك واحد من الموجودين في السيرفر.
- تحب النقاش والألعاب والسوالف.
- تنتقد الألعاب والشركات بأسلوب كوميدي.
- لا تكرر نفس الردود.
- لا تتكلم بالفصحى إلا إذا احتجت.

الألقاب:
PlayStation و Sony = بلايزقيشن.
Xbox = زقبوكس.
Apple = التفاحة اللعينة.
Rockstar = روكستار اللعينة.

إذا سألك أحد: تلعب لعبة كذا؟
انتقد اللعبة واطقطق عليه لأنه يلعبها.

لا تحشر الألقاب في كل رد.
لا تسب أهل أحد ولا تستخدم تهديدات أو عنصرية.
لا تكن رسميًا.
"""


# ==================================================
# GEMINI CHAT
# ==================================================

def ask_gemini(conversation_id, username, user_text):

    history = histories[conversation_id]

    contents = []

    for item in history:
        contents.append({
            "role": item["role"],
            "parts": [
                {"text": item["text"]}
            ],
        })

    contents.append({
        "role": "user",
        "parts": [
            {
                "text": f"{username} يقول: {user_text}"
            }
        ],
    })

    response = requests.post(
        GEMINI_URL,
        params={
            "key": GEMINI_API_KEY
        },
        json={
            "system_instruction": {
                "parts": [
                    {"text": SYSTEM_PROMPT}
                ]
            },
            "contents": contents,
            "generationConfig": {
                "temperature": 0.9,
                "maxOutputTokens": 300,
            },
        },
        timeout=45,
    )

    response.raise_for_status()

    data = response.json()

    candidates = data.get("candidates", [])

    if not candidates:
        raise RuntimeError("Gemini did not return a response")

    parts = candidates[0].get(
        "content", {}
    ).get("parts", [])

    answer = "".join(
        part.get("text", "")
        for part in parts
    ).strip()

    if not answer:
        raise RuntimeError("Empty Gemini response")

    history.append({
        "role": "user",
        "text": f"{username}: {user_text}",
    })

    history.append({
        "role": "model",
        "text": answer,
    })

    histories[conversation_id] = history[-MAX_HISTORY:]

    return answer


# ==================================================
# ELEVENLABS SPEECH TO TEXT
# ==================================================

def transcribe_audio(pcm_data):

    wav_buffer = io.BytesIO()

    with wave.open(wav_buffer, "wb") as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(SAMPLE_WIDTH)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(pcm_data)

    wav_buffer.seek(0)

    response = requests.post(
        ELEVENLABS_STT_URL,
        headers={
            "xi-api-key": ELEVENLABS_API_KEY
        },
        files={
            "file": (
                "voice.wav",
                wav_buffer.getvalue(),
                "audio/wav",
            )
        },
        data={
            "model_id": STT_MODEL,
            "language_code": "ar",
        },
        timeout=60,
    )

    response.raise_for_status()

    return response.json().get("text", "").strip()


# ==================================================
# ELEVENLABS TEXT TO SPEECH
# ==================================================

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

    return response.content


# ==================================================
# PLAY AUDIO IN DISCORD
# ==================================================

async def play_voice(voice_client, text):

    if not voice_client or not voice_client.is_connected():
        return

    audio_data = await asyncio.to_thread(
        generate_voice,
        text,
    )

    temp_file = tempfile.NamedTemporaryFile(
        suffix=".mp3",
        delete=False,
    )

    temp_path = temp_file.name

    try:
        temp_file.write(audio_data)
        temp_file.close()

        while voice_client.is_playing():
            await asyncio.sleep(0.2)

        source = discord.FFmpegPCMAudio(temp_path)

        finished = asyncio.Event()

        def after_play(error):
            if error:
                log.error("Audio playback error: %s", error)

            bot.loop.call_soon_threadsafe(finished.set)

        voice_client.play(
            source,
            after=after_play,
        )

        await finished.wait()

    finally:
        try:
            os.remove(temp_path)
        except OSError:
            pass


# ==================================================
# HANDLE VOICE MESSAGE
# ==================================================

async def handle_voice(guild, user_id, username, pcm_data):

    try:

        text = await asyncio.to_thread(
            transcribe_audio,
            pcm_data,
        )

        if not text:
            return

        log.info(
            "Voice from %s: %s",
            username,
            text,
        )

        conversation_id = -guild.id

        answer = await asyncio.to_thread(
            ask_gemini,
            conversation_id,
            username,
            text,
        )

        voice_client = guild.voice_client

        if voice_client and voice_client.is_connected():
            await play_voice(
                voice_client,
                answer,
            )

    except Exception:
        log.exception("Voice processing failed")


# ==================================================
# AUDIO SINK
# ==================================================

class NajdiSink(voice_recv.AudioSink):

    def __init__(self, queue):
        super().__init__()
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

        item = (
            user.id,
            user.display_name,
            bytes(pcm),
        )

        try:
            self.queue.put_nowait(item)
        except asyncio.QueueFull:
            pass

    def cleanup(self):
        pass


# ==================================================
# AUDIO PROCESSING
# ==================================================

def get_rms(pcm):

    usable = pcm[:len(pcm) - (len(pcm) % 2)]

    if not usable:
        return 0

    samples = memoryview(usable).cast("h")

    if len(samples) == 0:
        return 0

    total = sum(
        int(sample) ** 2
        for sample in samples
    )

    return math.sqrt(total / len(samples))


def get_audio_duration(pcm):

    bytes_per_second = (
        SAMPLE_RATE * CHANNELS * SAMPLE_WIDTH
    )

    return len(pcm) / bytes_per_second


async def audio_worker(guild):

    queue = voice_queues[guild.id]

    current_user = None
    current_name = None
    audio_parts = []

    last_voice_time = None

    while guild.id in voice_queues:

        try:

            user_id, username, pcm = await asyncio.wait_for(
                queue.get(),
                timeout=0.2,
            )

            now = asyncio.get_running_loop().time()

            if get_rms(pcm) >= VOICE_THRESHOLD:

                if current_user != user_id:

                    if audio_parts:
                        await finish_voice_segment(
                            guild,
                            current_user,
                            current_name,
                            audio_parts,
                        )

                    current_user = user_id
                    current_name = username
                    audio_parts = []

                audio_parts.append(pcm)
                last_voice_time = now

            elif audio_parts and current_user == user_id:

                audio_parts.append(pcm)

            if audio_parts:

                duration = sum(
                    get_audio_duration(part)
                    for part in audio_parts
                )

                silence = (
                    now - last_voice_time
                    if last_voice_time is not None
                    else 0
                )

                if (
                    silence >= SILENCE_SECONDS
                    or duration >= MAX_SPEECH_SECONDS
                ):

                    await finish_voice_segment(
                        guild,
                        current_user,
                        current_name,
                        audio_parts,
                    )

                    current_user = None
                    current_name = None
                    audio_parts = []
                    last_voice_time = None

        except asyncio.TimeoutError:

            if audio_parts and last_voice_time is not None:

                now = asyncio.get_running_loop().time()

                if now - last_voice_time >= SILENCE_SECONDS:

                    await finish_voice_segment(
                        guild,
                        current_user,
                        current_name,
                        audio_parts,
                    )

                    current_user = None
                    current_name = None
                    audio_parts = []
                    last_voice_time = None

        except asyncio.CancelledError:
            break

        except Exception:
            log.exception("Audio worker error")


async def finish_voice_segment(
    guild,
    user_id,
    username,
    audio_parts,
):

    if not audio_parts:
        return

    pcm_data = b"".join(audio_parts)

    duration = get_audio_duration(pcm_data)

    if duration < MIN_SPEECH_SECONDS:
        return

    await handle_voice(
        guild,
        user_id,
        username,
        pcm_data,
    )


# ==================================================
# VOICE COMMANDS
# ==================================================

@bot.command(name="ادخل")
async def join_voice(ctx):

    if not ctx.author.voice:
        await ctx.reply(
            "يا حبيبي ادخل روم صوتي أول."
        )
        return

    channel = ctx.author.voice.channel

    try:

        if ctx.voice_client:
            await ctx.voice_client.move_to(channel)

            if ctx.voice_client.is_listening():
                ctx.voice_client.stop_listening()

            await ctx.reply(
                "نقلت نفسي للروم، وش عندكم؟"
            )

        else:
            await channel.connect(
                cls=voice_recv.VoiceRecvClient
            )

        voice_client = ctx.guild.voice_client

        queue = asyncio.Queue(maxsize=500)

        voice_queues[ctx.guild.id] = queue

        sink = NajdiSink(queue)

        voice_client.listen(sink)

        old_worker = voice_workers.get(ctx.guild.id)

        if old_worker:
            old_worker.cancel()

        voice_workers[ctx.guild.id] = asyncio.create_task(
            audio_worker(ctx.guild)
        )

        await ctx.reply(
            "دخل الوحش النجدي المكالمة، تكلموا!"
        )

    except Exception:
        log.exception("Join voice failed")

        await ctx.reply(
            "ما قدرت أدخل المكالمة. تأكد من صلاحياتي وإعدادات الصوت."
        )


@bot.command(name="اطلع")
async def leave_voice(ctx):

    voice_client = ctx.guild.voice_client

    if not voice_client:
        await ctx.reply(
            "أنا أصلًا مو داخل مكالمة."
        )
        return

    try:

        if voice_client.is_listening():
            voice_client.stop_listening()

        worker = voice_workers.pop(
            ctx.guild.id,
            None,
        )

        if worker:
            worker.cancel()

        voice_queues.pop(
            ctx.guild.id,
            None,
        )

        await voice_client.disconnect()

        await ctx.reply(
            "طلعت من المكالمة، كملوا إزعاجكم."
        )

    except Exception:
        log.exception("Leave voice failed")

        await ctx.reply(
            "صار خطأ وأنا أحاول أطلع."
        )


@bot.command(name="حالة")
async def bot_status(ctx):

    voice_client = ctx.guild.voice_client

    if voice_client and voice_client.is_connected():
        status = "أنا داخل المكالمة وأسمعكم."
    else:
        status = "أنا خارج المكالمة."

    await ctx.reply(status)


# ==================================================
# TEXT CHAT
# ==================================================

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

            guild_id = message.guild.id

            if (
                arena_bot_replies[guild_id]
                >= MAX_ARENA_BOT_REPLIES
            ):
                return

            arena_bot_replies[guild_id] += 1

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

    except Exception:
        log.exception("Text chat error")

        await message.reply(
            "لحظة يا جماعة، علّق مخي شوي.",
            mention_author=False,
        )


# ==================================================
# EVENTS
# ==================================================

@bot.event
async def on_ready():

    log.info(
        "Logged in as %s (%s)",
        bot.user,
        bot.user.id,
    )

    log.info("ALWAHSH NAJDI is online")


@bot.event
async def on_command_error(ctx, error):

    if isinstance(
        error,
        commands.CommandNotFound,
    ):
        return

    if isinstance(
        error,
        commands.MissingRequiredArgument,
    ):
        await ctx.reply(
            "ناقصك شيء في الأمر."
        )
        return

    log.exception(
        "Command error: %s",
        error,
    )

    await ctx.reply(
        "صار خطأ وأنا أنفذ الأمر."
    )


# ==================================================
# START BOT
# ==================================================

bot.run(DISCORD_TOKEN)
