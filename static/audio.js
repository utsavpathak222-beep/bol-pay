// Records one spoken turn as 16 kHz mono WAV for POST /api/listen (Sarvam).
// Stops by itself: 1.5 s of quiet after speech, 8 s with no speech at all, or 12 s in total.
// A soft voice that never crosses the speech threshold is still sent if it was clearly above the room noise.
(() => {
  "use strict";
  const RATE = 16000, QUIET_MS = 1500, NO_SPEECH_MS = 8000, MAX_MS = 12000;
  const supported = !!(navigator.mediaDevices?.getUserMedia && (window.AudioContext || window.webkitAudioContext));

  function toWav(chunks, inRate) {
    const n = chunks.reduce((a, c) => a + c.length, 0);
    const all = new Float32Array(n);
    let o = 0; for (const c of chunks) { all.set(c, o); o += c.length; }
    // Average-down to 16 kHz (a crude low-pass, good enough for speech).
    const ratio = inRate / RATE, outLen = Math.floor(n / ratio);
    const pcm = new Int16Array(outLen);
    for (let i = 0; i < outLen; i++) {
      const a = Math.floor(i * ratio), b = Math.min(n, Math.floor((i + 1) * ratio));
      let s = 0; for (let j = a; j < b; j++) s += all[j];
      const v = Math.max(-1, Math.min(1, s / Math.max(1, b - a)));
      pcm[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
    }
    const buf = new ArrayBuffer(44 + pcm.length * 2), d = new DataView(buf);
    const str = (p, s) => { for (let i = 0; i < s.length; i++) d.setUint8(p + i, s.charCodeAt(i)); };
    str(0, "RIFF"); d.setUint32(4, 36 + pcm.length * 2, true); str(8, "WAVE"); str(12, "fmt ");
    d.setUint32(16, 16, true); d.setUint16(20, 1, true); d.setUint16(22, 1, true); d.setUint32(24, RATE, true);
    d.setUint32(28, RATE * 2, true); d.setUint16(32, 2, true); d.setUint16(34, 16, true); str(36, "data");
    d.setUint32(40, pcm.length * 2, true);
    new Int16Array(buf, 44).set(pcm);
    return new Blob([buf], { type: "audio/wav" });
  }

  // record({onSpeech}) -> {done: Promise<{wav: Blob|null, spoke: bool}>, stop()}
  // Rejects with the getUserMedia error (e.g. NotAllowedError) if the mic is blocked, or with
  // {name: "NoAudio"} if the browser never delivers sound (a suspended audio engine on some phones).
  function record({ onSpeech, onLevel } = {}) {
    let early = false;
    let stopFn = () => { early = true; };   // a tap to stop while the mic permission prompt is still open
    const done = (async () => {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
      if (early) { stream.getTracks().forEach((t) => t.stop()); return { wav: null, spoke: false }; }
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      if (ctx.state === "suspended") { try { await ctx.resume(); } catch { /* checked below */ } }
      const src = ctx.createMediaStreamSource(stream);
      // ScriptProcessor is old but works in every browser we target without a separate worklet file.
      const proc = ctx.createScriptProcessor(4096, 1, 1);
      const chunks = [];
      const t0 = performance.now();
      let spoke = false, lastLoud = t0, noise = 0.004, finished = false, frames = 0, peak = 0, quiet = 1, run = 0;
      return await new Promise((resolve, reject) => {
        let watchdog = null, noAudio = null;
        const finish = (err) => {
          if (finished) return; finished = true;
          clearTimeout(watchdog); clearTimeout(noAudio);
          try { proc.disconnect(); src.disconnect(); } catch { /* already gone */ }
          stream.getTracks().forEach((t) => t.stop()); ctx.close().catch(() => {});
          if (err) { reject(err); return; }
          // A soft speaker may never cross the threshold: keep the audio if it stood well above the room.
          const soft = !spoke && peak > Math.max(0.006, quiet * 4);
          resolve({ wav: spoke || soft ? toWav(chunks, ctx.sampleRate) : null, spoke: spoke || soft });
        };
        stopFn = () => finish();
        // Timers outside the audio callback, so a stalled audio engine cannot leave the mic open forever.
        watchdog = setTimeout(() => finish(), MAX_MS + 500);
        noAudio = setTimeout(() => { if (!frames) finish({ name: "NoAudio" }); }, 2500);
        proc.onaudioprocess = (e) => {
          frames++;
          const x = e.inputBuffer.getChannelData(0);
          chunks.push(new Float32Array(x));
          let sum = 0; for (let i = 0; i < x.length; i++) sum += x[i] * x[i];
          const rms = Math.sqrt(sum / x.length), now = performance.now();
          if (now - t0 > 300) { peak = Math.max(peak, rms); quiet = Math.min(quiet, rms); }   // skip the mic-open click
          if (!spoke) noise = noise * 0.9 + Math.min(rms, 0.02) * 0.1;   // learn the room's noise floor
          const loud = rms > Math.max(0.012, noise * 3);
          run = loud ? run + 1 : 0;      // speech needs two loud frames in a row: one click or blip is not speech
          if (onLevel) { try { onLevel(rms); } catch { /* drawing must never stop recording */ } }
          if (loud && (spoke || run >= 2)) { lastLoud = now; if (!spoke) { spoke = true; onSpeech && onSpeech(); } }
          if ((spoke && now - lastLoud > QUIET_MS) || (!spoke && now - t0 > NO_SPEECH_MS) || now - t0 > MAX_MS) finish();
        };
        src.connect(proc); proc.connect(ctx.destination);
      });
    })();
    return { done, stop: () => stopFn() };
  }

  window.BolRecorder = { supported, record };
})();
