(() => {
  const text = document.querySelector("#text");
  const generate = document.querySelector("#generate");
  const stop = document.querySelector("#stop");
  const download = document.querySelector("#download");
  const status = document.querySelector("#status");
  const progress = document.querySelector("#progress");
  let socket, identifier, requestId, audio, sampleRate, sequence, nextStart = 0, pcm = [], activeSources = 0, generationComplete = false, playbackId = 0;

  const setStatus = (message) => status.textContent = message;
  const command = (action, extra = {}) => socket.send(JSON.stringify({ command: "message", identifier, data: JSON.stringify({ action, ...extra }) }));

  function connect() {
    requestId = crypto.randomUUID();
    identifier = JSON.stringify({ channel: "TtsChannel", request_id: requestId });
    const protocol = location.protocol === "https:" ? "wss" : "ws";
    socket = new WebSocket(`${protocol}://${location.host}/cable`);
    socket.onopen = () => socket.send(JSON.stringify({ command: "subscribe", identifier }));
    socket.onclose = () => { generate.disabled = true; stop.disabled = true; setStatus("Disconnected — reconnecting…"); setTimeout(connect, 1000); };
    socket.onmessage = ({ data }) => receive(JSON.parse(data));
  }

  function receive(message) {
    if (message.type === "confirm_subscription") { generate.disabled = false; setStatus("Ready — Investmentpunk is warmed up."); return; }
    if (!message.message) return;
    const event = message.message;
    if (event.type !== "accepted" && event.request_id !== requestId) return;
    if (event.type === "accepted") { setStatus("Generating…"); stop.disabled = false; progress.value = 0.1; }
    if (event.type === "started") { setStatus("Streaming audio…"); progress.value = 0.25; }
    if (event.type === "format") { sampleRate = event.sample_rate; sequence = 0; nextStart = audio.currentTime + 0.08; }
    if (event.type === "pcm") {
      if (event.sequence !== sequence++) return;
      progress.value = Math.min(0.9, progress.value + 0.05);
      try { play(event.data); } catch (_) { command("stop"); setStatus("Invalid audio stream"); }
    }
    if (["complete", "cancelled", "error"].includes(event.type)) {
      generate.disabled = false;
      progress.value = event.type === "complete" ? 1 : 0;
      if (event.type === "complete") {
        generationComplete = true;
        setStatus("Playing…");
        finishPlayback();
      } else {
        stop.disabled = true;
        setStatus(event.type === "error" ? event.message : "Stopped");
      }
    }
  }

  function play(base64) {
    const raw = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
    pcm.push(raw);
    const samples = new Int16Array(raw.buffer);
    const buffer = audio.createBuffer(1, samples.length, sampleRate);
    const channel = buffer.getChannelData(0);
    for (let i = 0; i < samples.length; i++) channel[i] = samples[i] / 32768;
    const source = audio.createBufferSource();
    source.buffer = buffer;
    source.connect(audio.destination);
    nextStart = Math.max(nextStart, audio.currentTime + 0.04);
    source.start(nextStart);
    nextStart += buffer.duration;
    activeSources += 1;
    const id = playbackId;
    source.onended = () => {
      if (id === playbackId) { activeSources -= 1; finishPlayback(); }
    };
  }

  function finishPlayback() {
    if (!generationComplete || activeSources) return;
    stop.disabled = true;
    download.disabled = !pcm.length;
    setStatus("Done");
  }

  function wav() {
    const length = pcm.reduce((sum, chunk) => sum + chunk.length, 0);
    const output = new Uint8Array(44 + length);
    const view = new DataView(output.buffer);
    output.set([82, 73, 70, 70], 0); view.setUint32(4, 36 + length, true);
    output.set([87, 65, 86, 69, 102, 109, 116, 32], 8); view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); view.setUint16(22, 1, true); view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
    output.set([100, 97, 116, 97], 36); view.setUint32(40, length, true);
    let offset = 44; for (const chunk of pcm) { output.set(chunk, offset); offset += chunk.length; }
    return output;
  }

  generate.onclick = async () => {
    if (!text.value.trim()) return setStatus("Enter some text first.");
    generate.disabled = true;
    download.disabled = true;
    pcm = []; activeSources = 0; generationComplete = false; playbackId += 1;
    audio?.close();
    audio = new AudioContext();
    await audio.resume();
    command("generate", { text: text.value });
  };
  stop.onclick = () => { command("stop"); audio?.close(); nextStart = 0; playbackId += 1; activeSources = 0; generationComplete = false; stop.disabled = true; };
  download.onclick = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([wav()], { type: "audio/wav" }));
    link.download = "speakeasy.wav";
    link.click();
    URL.revokeObjectURL(link.href);
  };
  connect();
})();
