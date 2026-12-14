import asyncio
from collections import deque
from dataclasses import dataclass, field
import os
from pathlib import Path
import random
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials

import yt_dlp

load_dotenv()

DISCORD_TOKEN = (os.getenv("DISCORD_TOKEN") or "").strip()
SPOTIFY_CLIENT_ID = (os.getenv("SPOTIFY_CLIENT_ID") or "").strip()
SPOTIFY_CLIENT_SECRET = (os.getenv("SPOTIFY_CLIENT_SECRET") or "").strip()
ALLOWED_CHANNEL_ID = int((os.getenv("ALLOWED_CHANNEL_ID") or "0").strip() or "0")

DEFAULT_VOLUME = 0.5
GUILD_VOLUMES: dict[int, float] = {}

if not DISCORD_TOKEN or DISCORD_TOKEN.startswith("your_"):
    raise RuntimeError("Missing or placeholder DISCORD_TOKEN in .env")

sp = None
if (
    SPOTIFY_CLIENT_ID
    and SPOTIFY_CLIENT_SECRET
    and not SPOTIFY_CLIENT_ID.startswith("your_")
    and not SPOTIFY_CLIENT_SECRET.startswith("your_")
):
    sp = spotipy.Spotify(
        auth_manager=SpotifyClientCredentials(
            client_id=SPOTIFY_CLIENT_ID,
            client_secret=SPOTIFY_CLIENT_SECRET,
        )
    )

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)


def find_ffmpeg() -> str:
    bundled = Path(__file__).resolve().parent / ".venv" / "Scripts" / "ffmpeg.exe"
    if bundled.is_file():
        return str(bundled)
    executable = shutil.which("ffmpeg")
    if executable:
        return executable
    packages = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    installs = sorted(packages.glob("Gyan.FFmpeg_*/ffmpeg-*/bin/ffmpeg.exe"))
    if installs:
        return str(installs[-1])
    raise FileNotFoundError("FFmpeg was not found in PATH, .venv, or WinGet.")


def download_audio(query: str) -> tuple[str, str, TemporaryDirectory]:
    parsed = urlsplit(query) if query.startswith(("https://", "http://")) else None
    if query.startswith("spotify:") or (parsed and parsed.hostname == "open.spotify.com"):
        if sp is None:
            raise ValueError("Spotify credentials are missing from the active profile.")
        track = sp.track(query)
        artists = " ".join(artist["name"] for artist in track["artists"])
        query = f"{artists} {track['name']}"
        parsed = None

    target = query if parsed else f"ytsearch1:{query}"
    cache = TemporaryDirectory(prefix="amplitude-audio-")
    try:
        packages = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
        deno = shutil.which("deno") or next(packages.glob("DenoLand.Deno_*/deno.exe"), None)
        options = {
            "format": "bestaudio/best",
            "check_formats": "selected",
            "noplaylist": True,
            "playlistend": 1,
            "quiet": True,
            "noprogress": True,
            "socket_timeout": 15,
            "outtmpl": str(Path(cache.name) / "audio.%(ext)s"),
            "js_runtimes": {"deno": {"path": str(deno)} if deno else {}, "node": {}},
            "match_filter": yt_dlp.utils.match_filter_func("!is_live"),
        }
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(target, download=True)
            if info and "entries" in info:
                info = next((entry for entry in info["entries"] if entry), None)
            if info:
                filename = downloader.prepare_filename(info)
                if os.path.isfile(filename):
                    return info.get("title") or query, filename, cache
        raise ValueError("No downloadable audio was found. Live streams are unsupported.")
    except BaseException:
        cache.cleanup()
        raise


@bot.check
async def restrict_to_single_channel(ctx: commands.Context) -> bool:
    if ALLOWED_CHANNEL_ID and ctx.channel.id != ALLOWED_CHANNEL_ID:
        return False
    return True


async def ensure_requester_voice(ctx: commands.Context):
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Join a voice channel first so I know which channel to join.")
        return None

    target_channel = ctx.author.voice.channel
    vc = ctx.voice_client

    try:
        if vc is None or not vc.is_connected():
            vc = await target_channel.connect(timeout=15.0, reconnect=True)
        elif vc.channel.id != target_channel.id:
            await vc.move_to(target_channel)
        return vc
    except Exception as exc:
        print(
            f"[Voice Join Error] channel={target_channel.name} ({target_channel.id}) "
            f"-> {type(exc).__name__}: {exc}"
        )
        await ctx.send(f"Could not join **{target_channel.name}**: `{type(exc).__name__}`")
        return None


class PlaybackSource(discord.PCMVolumeTransformer):
    def __init__(self, source, volume, cache):
        super().__init__(source, volume=volume)
        self.cache = cache

    def cleanup(self):
        try:
            super().cleanup()
        finally:
            if self.cache is not None:
                self.cache.cleanup()


def start_audio_source(
    vc: discord.VoiceClient, guild_id: int, source_arg: str, cache: TemporaryDirectory | None, after
) -> None:
    raw_source = discord.FFmpegPCMAudio(
        source_arg,
        executable=find_ffmpeg(),
        before_options="-nostdin",
        options="-vn",
    )
    volume = GUILD_VOLUMES.get(guild_id, DEFAULT_VOLUME)
    source = PlaybackSource(raw_source, volume, cache)

    try:
        vc.play(source, after=after)
    except Exception:
        source.cleanup()
        raise


RADIO_GENRES = ("jazz", "funk", "soul", "disco", "rock", "blues", "house", "reggae")


@dataclass
class Radio:
    ctx: commands.Context
    style: str
    searches: deque[tuple[str, int]] = field(default_factory=deque)
    candidates: deque[tuple[str, str]] = field(default_factory=deque)
    heard: set[tuple[str, str]] = field(default_factory=set)

    def refill(self):
        if not self.searches:
            return
        query, offset = self.searches.popleft()
        page = sp.search(q=query, type="track", limit=10, offset=offset)["tracks"]
        if not page["items"] and not offset and self.style:
            query = self.style
            page = sp.search(q=query, type="track", limit=10)["tracks"]
        tracks = page["items"]
        if page.get("next"):
            self.searches.append((query, offset + 10))
        if not self.style:
            random.shuffle(tracks)
        for track in tracks:
            artists = " ".join(artist["name"] for artist in track["artists"])
            name = track["name"]
            key = (artists.casefold(), name.casefold())
            if key not in self.heard:
                self.heard.add(key)
                self.candidates.append((f"{artists} {name}", f"{name} — {artists}"))


@dataclass
class GuildPlayback:
    voice: discord.VoiceClient
    pending: deque[tuple[commands.Context, str]] = field(default_factory=deque)
    current: str | None = None
    worker: asyncio.Task | None = None
    radio: Radio | None = None


playback: dict[int, GuildPlayback] = {}
empty_channel_tasks: dict[int, asyncio.Task] = {}
EMPTY_CHANNEL_TIMEOUT = 60


@tasks.loop(seconds=15)
async def update_presence():
    titles = [state.current for state in playback.values() if state.current]
    name = titles[0][:128] if len(titles) == 1 else None
    if len(titles) > 1:
        name = f"Music in {len(titles)} servers"
    activity = discord.Activity(type=discord.ActivityType.listening, name=name) if name else None
    if getattr(bot.activity, "name", None) != name:
        await bot.change_presence(activity=activity)
        bot.activity = activity


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    if not update_presence.is_running():
        update_presence.start()
    for voice in bot.voice_clients:
        update_empty_channel_timer(voice)


@bot.event
async def on_disconnect():
    print("[Gateway] Disconnected; reconnecting.")


@bot.event
async def on_resumed():
    print("[Gateway] Session resumed.")


async def run_queue(guild_id: int, state: GuildPlayback):
    loop = asyncio.get_running_loop()
    try:
        while (state.pending or state.radio) and state.voice.is_connected():
            radio = None
            radio_title = None
            if state.pending:
                ctx, query = state.pending.popleft()
            else:
                radio = state.radio
                if not radio.candidates:
                    try:
                        await asyncio.to_thread(radio.refill)
                    except Exception as exc:
                        print(f"[Spotify Radio Error] {type(exc).__name__}: {exc}")
                        if state.radio is radio:
                            state.radio = None
                            await radio.ctx.send("Spotify Radio could not load tracks. Check the bot log.")
                        continue
                    if state.radio is not radio or state.pending:
                        continue
                    if not radio.candidates:
                        if radio.searches:
                            continue
                        state.radio = None
                        await radio.ctx.send("Spotify Radio ran out of fresh matches.")
                        continue
                query, radio_title = radio.candidates.popleft()
                ctx = radio.ctx
            cache = None
            finished = asyncio.Event()

            def after(error, finished=finished):
                if error:
                    print(f"[Playback Error] {error}")
                loop.call_soon_threadsafe(finished.set)

            try:
                if os.path.isfile(query):
                    title, source = os.path.basename(query), query
                else:
                    title, source, cache = await asyncio.to_thread(download_audio, query)
                if radio is not None and state.radio is not radio:
                    continue
                title = radio_title or title
                start_audio_source(state.voice, guild_id, source, cache, after)
                cache = None
                state.current = title
                await ctx.send(f"Now playing **{discord.utils.escape_markdown(title[:300])}**. "
                               f"**{len(state.pending)}** in queue.",
                               allowed_mentions=discord.AllowedMentions.none())
                await finished.wait()
            except (FileNotFoundError, ValueError) as exc:
                await ctx.send(str(exc), allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException as exc:
                print(f"[Playback Message Error] {exc}")
                if state.current:
                    await finished.wait()
            except Exception as exc:
                print(f"[Playback Start Error] {type(exc).__name__}: {exc}")
                await ctx.send("Could not start playback. Check the bot log for details.")
            finally:
                state.current = None
                if cache is not None:
                    cache.cleanup()
    finally:
        if playback.get(guild_id) is state:
            playback.pop(guild_id)


@bot.command(name="play", aliases=["yt"])
@commands.guild_only()
@commands.max_concurrency(1, per=commands.BucketType.guild, wait=True)
async def play(ctx: commands.Context, *, query: str = ""):
    cleaned = query.strip()
    if not cleaned:
        await ctx.send("Provide a song name, YouTube link, or Spotify track link.")
        return
    state = playback.get(ctx.guild.id)
    if state and state.voice.is_connected():
        if not ctx.author.voice or ctx.author.voice.channel != state.voice.channel:
            await ctx.send("Join the bot’s voice channel to add tracks.")
            return
        state.pending.append((ctx, cleaned))
        await ctx.send(f"Added to the queue. **{len(state.pending)}** waiting.")
        return

    vc = await ensure_requester_voice(ctx)
    if vc is None:
        return
    state = GuildPlayback(vc)
    state.pending.append((ctx, cleaned))
    playback[ctx.guild.id] = state
    state.worker = asyncio.create_task(run_queue(ctx.guild.id, state))


@bot.command(name="radio", aliases=["Radio"])
@commands.guild_only()
@commands.max_concurrency(1, per=commands.BucketType.guild, wait=True)
async def radio_command(ctx: commands.Context, *, style: str = ""):
    style = " ".join(style.split())
    guild_id = ctx.guild.id
    state = playback.get(guild_id)
    if style.casefold() == "off":
        if state:
            state.radio = None
        await ctx.send("Spotify Radio is off.")
        return
    if sp is None:
        await ctx.send("Add Spotify credentials to the active profile to use Spotify Radio.")
        return
    if len(style) > 100:
        await ctx.send("Use a genre or style up to 100 characters.")
        return
    if state and state.voice.is_connected():
        if not ctx.author.voice or ctx.author.voice.channel != state.voice.channel:
            await ctx.send("Join the bot’s voice channel to change the radio.")
            return
    else:
        voice = await ensure_requester_voice(ctx)
        if voice is None:
            return
        state = GuildPlayback(voice)
        playback[guild_id] = state

    genres = [style] if style else random.sample(RADIO_GENRES, k=len(RADIO_GENRES))
    searches = deque((f'genre:"{genre.replace(chr(34), "")}"', 0) for genre in genres)
    state.radio = Radio(ctx, style, searches)
    if state.worker is None:
        state.worker = asyncio.create_task(run_queue(guild_id, state))
    label = discord.utils.escape_markdown(style) if style else "Shuffle"
    await ctx.send(f"Spotify Radio on · **{label}**.",
                   allowed_mentions=discord.AllowedMentions.none())


@bot.command(name="nowplaying", aliases=["np"])
@commands.guild_only()
async def now_playing(ctx: commands.Context):
    state = playback.get(ctx.guild.id)
    if not state or not state.current:
        await ctx.send("Preparing the next track." if state else "Nothing is playing.")
        return
    await ctx.send(f"Now playing **{discord.utils.escape_markdown(state.current[:300])}**. "
                   f"**{len(state.pending)}** in queue.",
                   allowed_mentions=discord.AllowedMentions.none())


@bot.command(name="queue", aliases=["q"])
@commands.guild_only()
async def show_queue(ctx: commands.Context, page: int = 1):
    state = playback.get(ctx.guild.id)
    pending = list(state.pending) if state else []
    if not pending:
        await ctx.send("The queue is empty.")
        return
    pages = (len(pending) + 9) // 10
    if not 1 <= page <= pages:
        await ctx.send(f"Choose a queue page from 1 to {pages}.")
        return
    offset = (page - 1) * 10
    lines = [f"**{len(pending)}** in queue · Page {page}/{pages}"]
    for position, (_, query) in enumerate(pending[offset:offset + 10], offset + 1):
        label = discord.utils.escape_markdown(" ".join(query.split())[:75])
        lines.append(f"{position}. {label}")
    await ctx.send("\n".join(lines), allowed_mentions=discord.AllowedMentions.none(),
                   suppress_embeds=True)


@bot.command(name="skip")
@commands.guild_only()
async def skip(ctx: commands.Context):
    state = playback.get(ctx.guild.id)
    if state and state.current:
        state.voice.stop()
        await ctx.send("Skipped the current track.")
    else:
        await ctx.send("Nothing is playing right now.")


@bot.command(name="clear")
@commands.guild_only()
async def clear_queue(ctx: commands.Context):
    state = playback.get(ctx.guild.id)
    if not state or not state.pending:
        await ctx.send("The queue is already empty.")
        return
    count = len(state.pending)
    state.pending.clear()
    await ctx.send(f"Cleared **{count}** from the queue.")


def cancel_queue(guild_id: int):
    state = playback.pop(guild_id, None)
    if state and state.worker:
        state.worker.cancel()


def channel_has_listeners(channel):
    return any(not member.bot for member in channel.members)


async def leave_empty_channel(voice, channel):
    guild_id = voice.guild.id
    try:
        await asyncio.sleep(EMPTY_CHANNEL_TIMEOUT)
        if voice.is_connected() and voice.channel == channel and not channel_has_listeners(channel):
            empty_channel_tasks.pop(guild_id, None)
            cancel_queue(guild_id)
            await voice.disconnect()
            print(f"[Voice] Left {channel.name} after {EMPTY_CHANNEL_TIMEOUT}s without listeners.")
    except discord.DiscordException as exc:
        print(f"[Voice Idle Disconnect Error] {exc}")
    finally:
        if empty_channel_tasks.get(guild_id) is asyncio.current_task():
            empty_channel_tasks.pop(guild_id, None)


def update_empty_channel_timer(voice, channel=None):
    guild_id = voice.guild.id
    channel = channel or voice.channel
    occupied = not channel or channel_has_listeners(channel)
    if occupied:
        timer = empty_channel_tasks.pop(guild_id, None)
        if timer is not None and timer is not asyncio.current_task():
            timer.cancel()
    if not occupied and guild_id not in empty_channel_tasks:
        empty_channel_tasks[guild_id] = asyncio.create_task(leave_empty_channel(voice, channel))


@bot.event
async def on_voice_state_update(member, before, after):
    if before.channel == after.channel:
        return
    if bot.user and member.id == bot.user.id:
        timer = empty_channel_tasks.pop(member.guild.id, None)
        if timer is not None and timer is not asyncio.current_task():
            timer.cancel()
        if after.channel is None:
            cancel_queue(member.guild.id)
            return
    voice = member.guild.voice_client
    if voice and bot.user and member.id == bot.user.id:
        update_empty_channel_timer(voice, after.channel)
    elif voice and voice.channel in (before.channel, after.channel):
        update_empty_channel_timer(voice)


@bot.command(name="stop")
@commands.guild_only()
async def stop(ctx: commands.Context):
    cancel_queue(ctx.guild.id)
    if ctx.voice_client:
        await ctx.voice_client.disconnect()
        await ctx.send("Stopped, cleared the queue, and disconnected.")


@bot.command(name="vol", aliases=["Vol", "VOL", "volume", "Volume"])
async def set_volume(ctx: commands.Context, level: int | None = None):
    if ctx.guild is None:
        return

    if level is None:
        cur_pct = round(GUILD_VOLUMES.get(ctx.guild.id, DEFAULT_VOLUME) * 100)
        await ctx.send(f"Current volume: **{cur_pct}%** (use `!vol 0-100`).")
        return

    if level < 0 or level > 100:
        await ctx.send("Volume must be between **0** and **100** (e.g., `!vol 50`).")
        return

    scalar = level / 100.0
    GUILD_VOLUMES[ctx.guild.id] = scalar

    vc = ctx.voice_client
    if vc and vc.source and isinstance(vc.source, discord.PCMVolumeTransformer):
        vc.source.volume = scalar

    await ctx.send(f"Volume set to **{level}%**.")


if __name__ == "__main__":
    bot.run(DISCORD_TOKEN)
