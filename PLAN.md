# SpeakEasy plan

## Goal

A localhost Rails app with a vanilla-JS text box that starts playing Qwen3-TTS audio as soon as chunks arrive. The persistent local TTS worker loads the cached MLX model and the **Investment Punk** voice once at startup; a request must never load either.

**Pinned runtime:** Ruby `3.3.9` (`.ruby-version`). The browser UI is plain JavaScript with no Node build step.

## Architecture

`browser → ActionCable → Rails → persistent direct-MLX worker`

- Rails is the single local web server and owns validation, request IDs, and ActionCable authorization.
- The worker is a long-running local process. It owns the model, voice prompt, and GPU/MLX inference. Rails communicates with it over localhost-only HTTP.
- The worker emits ordered PCM chunks plus the sample rate. Rails relays them through an ActionCable `TtsChannel`.
- The browser feeds decoded chunks to a Web Audio `AudioContext`, scheduled slightly ahead of `currentTime` so playback is gap-free. It does not wait for a complete WAV.
- Keep the first version single-request-at-a-time: rejecting/cancelling a previous generation is smaller and safer than managing a queue.

## Checklist

### 1. Verify the local inference path

- [x] Activate Ruby `3.3.9` with RVM.
- [x] Locate the installed Voicebox executable/app and record its exact version and invocation in this document.
- [x] Confirm the cached model resolves without downloading:
  `/Users/thomasranker/.cache/huggingface/hub/models--mlx-community--Qwen3-TTS-12Hz-0.6B-Base-bf16`.
- [x] List Voicebox predefined voices and confirm the exact Investment Punk identifier. If unavailable, stop and choose an existing voice rather than silently substituting one.
- [x] Generate one short phrase from the terminal, capturing model/voice flags, sample rate, output format, first-audio latency, and total duration.
- [x] Determine whether Voicebox can emit incremental PCM: it returns a completed WAV (direct test: first byte and completion both 3.208 s).
- [x] Use the direct MLX/Python API for true incremental PCM chunking; Voicebox is no longer in the inference path.

**Done when:** one repeatable local command generates Investment Punk speech using the cached model only.

### 2. Bootstrap the minimal Rails app

- [x] Create the Rails app in this directory using Ruby `3.3.9`; keep Rails defaults and import maps/vanilla JavaScript—no frontend framework.
- [x] Add only the gems required for ActionCable (normally already in Rails); do not add Redis for one local process.
- [x] Add a root page with text input, Generate and Stop buttons, connection/status text, and an audio progress indicator.
- [x] Configure ActionCable with the async adapter for development and mount its default `/cable` endpoint.
- [x] Add `.gitignore` entries for generated audio, logs, and local worker socket/PID files.

**Done when:** `bin/rails server` serves the page and the browser connects to `TtsChannel`.

### 3. Build the always-warm TTS worker

- [x] Implement a small local worker around the direct MLX API.
- [x] Load the model from the explicit cache/snapshot path at worker boot, run one short warm-up generation, then load/cache the Investment Punk voice conditioning data.
- [x] Expose `synthesize(request_id, text)` and `cancel(request_id)` over the local transport; validate a maximum text length before inference.
- [x] Stream little-endian, mono PCM chunks with sequence number and sample rate; send explicit `started`, `complete`, `cancelled`, and error events.
- [x] Ensure worker errors do not kill Rails, and refuse concurrent generations while one is running.
- [x] Provide a single development command/script that starts the worker before Rails and shuts it down cleanly.

**Done when:** starting the worker once causes subsequent short requests to begin inference without model or voice reloads.

### 4. Relay streams through Rails and ActionCable

- [x] Add `TtsChannel` actions for `generate` and `stop`.
- [x] Validate text is present, bounded, and UTF-8; associate every event with a request ID.
- [x] Relay worker events in order and drop chunks for cancelled/superseded request IDs.
- [x] Transmit binary PCM where the chosen ActionCable client/server path supports it; otherwise use Base64 only as the local-development fallback and document its overhead.
- [x] Log latency milestones: accepted, first worker chunk, first cable chunk, complete/error.

**Done when:** a browser request receives multiple ordered audio chunks before synthesis completes.

### 5. Implement browser streaming playback

- [x] Write plain JavaScript to subscribe to `TtsChannel`, submit text, and display connection/generation state.
- [x] Convert each PCM chunk to an `AudioBuffer` and schedule it at `max(nextStartTime, audioContext.currentTime + small_lead)`.
- [x] Resume `AudioContext` from the Generate click to satisfy browser autoplay policy.
- [x] Stop cancels the server request and clears scheduled/active audio for that request.
- [x] Handle reconnects, malformed chunks, worker errors, and an empty response without leaving controls stuck.

**Done when:** audio begins before the full utterance is generated, plays without obvious gaps, and Stop silences it promptly.

### 6. Verify and document operation

- [x] Add one focused automated check for request validation/event ordering and one manual smoke checklist for browser playback.
- [ ] Re-run the browser/manual matrix against the direct-MLX worker: short text, multi-sentence text, Stop mid-stream, a second Generate during playback, worker restart, and browser refresh.
- [x] Measure cold worker boot, first audio after warm-up, and subsequent first-audio latency; record results here.
- [x] Document startup, shutdown, model path, selected voice identifier, and troubleshooting in `README.md`.

**Done when:** a fresh terminal can start the worker and Rails, generate Investment Punk audio locally without a network request, and play it incrementally in the browser.

## Implementation record

- [x] Voicebox 0.3 was removed from the inference path. `script/tts_worker.py` loads MLX directly and serves localhost-only NDJSON PCM at `127.0.0.1:5056`.
- [x] The selected cached MLX repository is `mlx-community/Qwen3-TTS-12Hz-0.6B-Base-bf16`.
- [x] The selected predefined profile is `Investmentpunk` (`d0c61f13-9754-4946-8829-c3902ed5b3e2`), and `bin/speakeasy` warms it with the model before Rails starts.
- [x] Direct MLX emits mono 16-bit PCM at 24 kHz. The selected 0.6B model yielded its first inference chunk at 0.30 s and produced 17.20 s of audio in 15.28 s (1.13× realtime). Rails logs first-worker and first-cable-chunk latency for each later request.
- [x] Rails, `TtsChannel`, the PCM relay, native WebSocket client, and Web Audio scheduler are implemented. Rails now relays direct-MLX `started, format, pcm…, complete` events without WAV parsing or sentence grouping.
- [x] Automated checks cover WAV parsing and ActionCable request-ID/text validation (`bin/rails test`); autoloading passes (`bin/rails zeitwerk:check`).
- [x] Browser smoke test: Playwright loaded the local page, generated direct-MLX audio through the native WebSocket client, reached `Done`, and stopped a second long stream. Listening quality, worker restart, browser refresh, and Generate-while-busy remain manual checks.
- [x] Direct MLX generation against the cached 0.6B Base model and Investmentpunk's reference WAV/transcript sustains realtime output. The profile conditioning is loaded once at worker boot and cached by MLX.
- [x] `bin/speakeasy` re-executes through RVM Ruby 3.3.9 when the invoking shell has a different default Ruby.

## Deferred

- Multiple simultaneous jobs, persistence/history, authentication, production deployment, and a custom queue are intentionally out of scope. Add them only if localhost single-user use proves insufficient.
