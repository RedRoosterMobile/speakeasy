# SpeakEasy

Local streaming text-to-speech UI: Rails + ActionCable + direct MLX Qwen3-TTS.

## Run on macOS

Requires an Apple-silicon Mac, Ruby 3.3.9, Python 3, a local Qwen model snapshot, and a WAV voice reference you have permission to use. The app never downloads a model while it runs.

```bash
# One-time project setup (install Ruby 3.3.9 with your preferred version manager)
bundle install
python3 -m venv .venv
.venv/bin/pip install mlx-audio

# Download the model once, outside the repository
.venv/bin/hf download mlx-community/Qwen3-TTS-12Hz-0.6B-Base-bf16 \
  --local-dir "$HOME/Library/Application Support/SpeakEasy/qwen3-tts"
```

Create a short mono WAV reference and record its exact transcript. Then start the app with paths for that machine:

```bash
TTS_SNAPSHOT="$HOME/Library/Application Support/SpeakEasy/qwen3-tts" \
TTS_REFERENCE_AUDIO="$HOME/Library/Application Support/SpeakEasy/my-voice.wav" \
TTS_REFERENCE_TEXT="The exact words spoken in my-voice.wav" \
bin/speakeasy
```

Open http://localhost:3000. `bin/speakeasy` starts `script/tts_worker.py`, waits for it to load and warm, then starts Rails. Press `Ctrl-C` to stop both processes. The worker runs offline (`HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`) after the one-time model download.

The developer defaults point to a **custom Voicebox voice reference** created for this Qwen model on the original machine. It is not a built-in Qwen/MLX voice and is not included with this project. New users should create their own Voicebox reference (or use a WAV they have permission to use) and pass the three `TTS_*` values above. Voicebox is not required at runtime.

The worker is localhost-only at `http://127.0.0.1:5056`. It streams NDJSON events containing 24 kHz mono signed-16-bit little-endian PCM (Base64 encoded for the Rails/ActionCable JSON path). Rails forwards the chunks unchanged and the browser schedules them through Web Audio. Stop signals the worker and closes Rails' response stream; the worker stops at the next streamed MLX chunk.

## Measured local latency

A direct MLX benchmark of the selected 0.6B model produced 17.20 s of audio in 15.28 s (1.13× realtime), with its first chunk at 0.30 s. This sustains long streaming playback on this machine; exact latency varies by text and hardware.

## Manual smoke checklist

- Generate short and multi-sentence text; audio should begin before `Done`.
- After playback reaches `Done`, click **Download WAV** and verify the saved file plays.
- Click **Stop** during a long utterance, then generate again.
- Click Generate while busy (it remains disabled), refresh the page, and generate again.
- Stop `bin/speakeasy`, start it again, and verify it warms then serves another request.

## Test

```bash
bin/rails test
# In a second terminal after bin/speakeasy is ready:
node script/browser_smoke.mjs
```
