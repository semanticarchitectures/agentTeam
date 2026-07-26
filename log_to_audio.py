"""Convert simulation_log.json to audio with distinct voices per agent.

Uses OpenAI's TTS API to assign different voices to each crew member,
then concatenates all clips into a single MP3 file.

Usage:
    python3 log_to_audio.py [--input simulation_log.json] [--output mission_audio.mp3]

Requires:
    pip install openai pydub
    Also needs ffmpeg installed: brew install ffmpeg
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

from openai import OpenAI
from pydub import AudioSegment

# Map each agent/sender to a distinct OpenAI TTS voice
VOICE_MAP: dict[str, str] = {
    "COMMANDER": "onyx",       # Deep, authoritative male
    "COPILOT": "echo",         # Neutral male
    "NAVIGATOR": "fable",      # Warm, expressive
    "LOADMASTER": "nova",      # Energetic female
    "ATC": "shimmer",          # Clear female
    "ORCHESTRATOR": "alloy",   # Neutral narrator
    "SCENARIO": "alloy",       # Neutral narrator
    "MESSAGE_BUS": "alloy",    # System voice
}

DEFAULT_VOICE = "alloy"

# Pause durations (ms) between messages
PAUSE_BETWEEN_MESSAGES_MS = 800
PAUSE_BETWEEN_PHASES_MS = 2000


def load_log(path: Path) -> list[dict]:
    """Load and return the simulation log entries."""
    with open(path) as f:
        return json.load(f)


def filter_messages(log: list[dict], skip_system: bool = True) -> list[dict]:
    """Filter log to only meaningful messages (skip bus warnings etc)."""
    filtered = []
    for entry in log:
        sender = entry["data"].get("from", "")
        body = entry["data"].get("body", "")

        # Skip MESSAGE_BUS warnings
        if sender == "MESSAGE_BUS":
            continue

        # Skip empty or "no response" entries
        if not body.strip():
            continue
        body_upper = body.strip().upper()
        if body_upper in ("[NO RESPONSE]", "NO RESPONSE", "[SILENCE]"):
            continue
        if "no response required" in body.lower() or "no response needed" in body.lower():
            continue

        filtered.append(entry)
    return filtered


def format_line(entry: dict) -> str:
    """Format a log entry as a spoken line with callsign prefix."""
    sender = entry["data"].get("from", "UNKNOWN")
    to = entry["data"].get("to", "")
    body = entry["data"].get("body", "")

    # Add a brief spoken prefix so listeners know who's talking
    if to and to != "ALL":
        prefix = f"{sender} to {to}: "
    else:
        prefix = f"{sender}: "

    return prefix + body


def synthesize_line(client: OpenAI, text: str, voice: str, output_path: Path) -> None:
    """Generate TTS audio for a single line and save to file."""
    # OpenAI TTS has a 4096 char limit per request; truncate if needed
    if len(text) > 4000:
        text = text[:4000] + "..."

    response = client.audio.speech.create(
        model="tts-1",
        voice=voice,
        input=text,
    )
    response.stream_to_file(str(output_path))


def main():
    parser = argparse.ArgumentParser(description="Convert simulation log to audio")
    parser.add_argument("--input", type=Path, default=Path("simulation_log.json"))
    parser.add_argument("--output", type=Path, default=Path("mission_audio.mp3"))
    parser.add_argument("--skip-system", action="store_true", default=True,
                        help="Skip ORCHESTRATOR/SCENARIO messages (default: include them as narrator)")
    parser.add_argument("--include-narrator", action="store_true",
                        help="Include ORCHESTRATOR and SCENARIO messages as narrator voice")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"Error: {args.input} not found")
        return 1

    client = OpenAI()
    log = load_log(args.input)
    messages = filter_messages(log)

    if not args.include_narrator:
        # Also skip ORCHESTRATOR/SCENARIO unless --include-narrator
        agent_callsigns = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}
        messages = [m for m in messages if m["data"].get("from") in agent_callsigns]

    print(f"Processing {len(messages)} messages...")

    # Generate audio clips
    silence_short = AudioSegment.silent(duration=PAUSE_BETWEEN_MESSAGES_MS)
    silence_long = AudioSegment.silent(duration=PAUSE_BETWEEN_PHASES_MS)
    combined = AudioSegment.empty()

    with tempfile.TemporaryDirectory() as tmpdir:
        for i, entry in enumerate(messages):
            sender = entry["data"].get("from", "UNKNOWN")
            body = entry["data"].get("body", "")
            voice = VOICE_MAP.get(sender, DEFAULT_VOICE)

            # Detect phase transitions for longer pauses
            is_phase = "PHASE" in body and ("INITIATED" in body or "Beginning phase" in body)

            text = format_line(entry)
            clip_path = Path(tmpdir) / f"clip_{i:04d}.mp3"

            print(f"  [{i+1}/{len(messages)}] {sender} ({voice}): {text[:60]}...")
            synthesize_line(client, text, voice, clip_path)

            # Load and append
            clip = AudioSegment.from_mp3(str(clip_path))
            if is_phase:
                combined += silence_long
            else:
                combined += silence_short
            combined += clip

    # Export final audio
    combined.export(str(args.output), format="mp3")
    duration_sec = len(combined) / 1000
    print(f"\nDone! Written to {args.output} ({duration_sec:.1f}s, {duration_sec/60:.1f} min)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
