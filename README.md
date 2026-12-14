# Amplitude

Discord audio terminal with a Tkinter desktop GUI, multi-profile credential management, queue and volume controls, and optional Spotify Radio.

## Features

- **Desktop GUI (gui.py / Amplitude.bat):** Start, stop, or restart the bot, monitor gateway state and activity logs, minimize to the system tray (pystray + Pillow), and manage credential profiles synced to .env.
- **Playback & Queue (bot.py):** Play song queries, YouTube links, or Spotify track links in a requester's voice channel using yt-dlp and FFmpeg.
- **Spotify Radio:** Queue tracks by genre/style or shuffle across built-in styles (jazz, funk, soul, disco, rock, blues, house, reggae).
- **Voice & Channel Controls:** Adjust per-guild volume (0-100%), skip/clear/stop playback, restrict commands to a single channel ID, and auto-disconnect after 60 seconds without human listeners.

## Requirements

- Windows with Python 3 and a .venv virtual environment (or system Python)
- FFmpeg available in .venv\Scripts\ffmpeg.exe, PATH, or WinGet (Gyan.FFmpeg_*)
- Optional Deno (DenoLand.Deno_*) or Node.js if required by yt-dlp JS runtimes
- Python packages listed in requirements.txt (discord.py[voice]==2.7.1, davey==0.1.6, python-dotenv, spotipy, yt-dlp[default], pystray, Pillow)

## Setup

1. Create and activate a virtual environment, then install dependencies:
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
2. Create profiles.json and .env from profiles.example.json and .env.example (both profiles.json and .env are gitignored):
   - DISCORD_TOKEN: Discord bot token with Message Content Intent enabled
   - SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET: Optional Spotify app credentials for Spotify links and Spotify Radio
   - ALLOWED_CHANNEL_ID: Optional channel ID to restrict bot commands to one channel (0 or blank allows any channel)

## Running Amplitude

- **GUI (Windows):** Run Amplitude.bat or python gui.py. Saving or switching a profile in the GUI updates profiles.json and syncs .env.
- **CLI / PowerShell:** Run .\run.ps1 or python bot.py.

## Commands

- !play <query or url> (alias: !yt): Join your voice channel and play or queue a track.
- !radio [style | off] (alias: !Radio): Start Spotify Radio with a style/genre, shuffle genres, or turn it off.
- !nowplaying (alias: !np): Show the current track and queue count.
- !queue [page] (alias: !q): List queued tracks (10 per page).
- !skip: Skip the current track.
- !clear: Clear waiting items from the queue.
- !stop: Cancel playback/radio, clear the queue, and disconnect from voice.
- !vol [0-100] (aliases: !volume, etc.): View or set the guild playback volume percentage.
