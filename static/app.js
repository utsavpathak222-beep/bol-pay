// Bol Pay front end: the browser listens (Web Speech API), the server decides, the browser speaks.
// The UPI PIN stays on this page: the server only hears that the keypad step finished.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = { reply: $("reply"), heard: $("heard"), speak: $("speak"), label: $("speak-label"), sheet: $("sheet"),
    body: $("sheet-body"), history: $("history"), sr: $("sr"), typed: $("typed"), input: $("typed-input"),
    drop: $("drop"), ai: $("ai-status"), mic: $("mic-status") };

  const store = {
    get(k) { try { return sessionStorage.getItem(k) || localStorage.getItem(k); } catch { return null; } },
    set(k, v, local) { try { (local ? localStorage : sessionStorage).setItem(k, v); } catch { /* private mode */ } },
  };
  let session = store.get("bolpay-session");
  let recogLang = store.get("bolpay-lang") || "en-IN";
  let started = false, listening = false, speaking = false, recog = null, gotResult = false, silenceTimer = null;
  let last = null, pendingTimer = null;

  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const synth = window.speechSynthesis;

  // ---------- sound cues ----------
  let audio = null;
  function tone(freq, ms, when = 0, type = "sine", vol = 0.15) {
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      const o = audio.createOscillator(), g = audio.createGain(), t = audio.currentTime + when;
      o.type = type; o.frequency.value = freq; g.gain.setValueAtTime(vol, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + ms / 1000);
      o.connect(g).connect(audio.destination); o.start(t); o.stop(t + ms / 1000 + 0.02);
    } catch { /* no audio: voice and text still work */ }
  }
  const cue = { listen: () => tone(880, 120), stop: () => tone(440, 120), ok: () => { tone(660, 120); tone(990, 200, 0.13); } };

  // ---------- server ----------
  async function send(event) {
    setBusy(true);
    try {
      const res = await fetch("/api/turn", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session, event }) });
      if (!res.ok) throw new Error(res.status);
      const data = await res.json();
      session = data.session; store.set("bolpay-session", session);
      render(data);
    } catch {
      render({ reply: "I could not reach Bol Pay. Check the internet and try again. Nothing was paid.", lang: "en", listen: false, card: null });
    } finally { setBusy(false); }
  }

  function render(data) {
    last = data;
    el.reply.textContent = data.reply || "";
    el.reply.lang = data.lang === "hi" ? "hi" : "en";
    if (data.history) renderHistory(data.history);
    renderCard(data.card);
    speakOut(data.reply, data.lang, data.slow, () => { if (data.listen && !data.card?.type?.match(/pin|scan|done|pending/)) listen(); });
  }

  // ---------- speech out ----------
  function pickVoice(lang) {
    const voices = synth ? synth.getVoices() : [];
    const want = lang === "hi" ? ["hi-IN", "hi"] : ["en-IN", "en-GB", "en"];
    for (const w of want) { const v = voices.find((x) => x.lang.replace("_", "-").startsWith(w)); if (v) return v; }
    return null;
  }
  function speakOut(text, lang, slow, after) {
    if (!synth || !text) { after && after(); return; }
    synth.cancel();
    // Chrome cuts off long utterances (~15 s) and then never fires onend, so speak sentence by sentence.
    const parts = text.match(/[^.?!।]+[.?!।]?/g)?.map((x) => x.trim()).filter(Boolean) || [text];
    const v = pickVoice(lang);
    let done = false, guard = null;
    const finish = () => {
      if (done) return; done = true; clearTimeout(guard); speaking = false; updateButton();
      if (after) setTimeout(after, 350);   // a short gap so the mic does not catch the end of our own voice
    };
    const sayPart = (i) => {
      if (done) return;
      if (i >= parts.length) { finish(); return; }
      const u = new SpeechSynthesisUtterance(parts[i]);
      u.lang = lang === "hi" ? "hi-IN" : "en-IN";
      if (v) u.voice = v;
      u.rate = slow ? 0.72 : 0.95;
      clearTimeout(guard);
      guard = setTimeout(() => sayPart(i + 1), 2500 + parts[i].length * (slow ? 140 : 100));
      u.onend = () => sayPart(i + 1);
      u.onerror = (e) => { if (e.error !== "interrupted" && e.error !== "canceled") sayPart(i + 1); };
      synth.speak(u);
    };
    speaking = true; updateButton();
    stopSpeaking = () => { done = true; clearTimeout(guard); synth.cancel(); speaking = false; updateButton(); };
    sayPart(0);
  }
  let stopSpeaking = () => {};

  // ---------- speech in ----------
  function listen() {
    if (!Recognition) { el.input.focus(); return; }
    if (listening) return;
    stopSpeaking();
    recog = new Recognition();
    recog.lang = recogLang; recog.interimResults = true; recog.maxAlternatives = 3; recog.continuous = false;
    gotResult = false;
    let spoke = false, heardSoFar = null;
    const submit = (text, alts, conf) => {
      if (gotResult || !text) return;
      gotResult = true; stopListening();
      send({ type: "utterance", text, alternatives: alts, confidence: conf });
    };
    recog.onresult = (e) => {
      // Rebuild from all results: Chrome sometimes ends a session without ever marking a result final,
      // so we keep the latest text and submit it on end instead of treating it as silence.
      const res = Array.from(e.results);
      const text = res.map((r) => r[0].transcript).join(" ").replace(/\s+/g, " ").trim();
      const lastRes = res[res.length - 1];
      heardSoFar = { text, alts: Array.from(lastRes).slice(1).map((a) => a.transcript.trim()).filter(Boolean),
        conf: lastRes[0].confidence || 0 };
      el.heard.textContent = text;
      if (res.every((r) => r.isFinal)) submit(text, heardSoFar.alts, heardSoFar.conf || 1);
    };
    recog.onspeechstart = () => { spoke = true; clearTimeout(silenceTimer); hardStop = setTimeout(() => recog && recog.stop(), 12000); };
    recog.onerror = (e) => {
      const msg = {
        "not-allowed": "Microphone permission is off. Allow it for this site in Chrome, or use Type instead.",
        "service-not-allowed": "Microphone permission is off. Allow it for this site in Chrome, or use Type instead.",
        "audio-capture": "No microphone found. Plug one in, or use Type instead.",
        "network": "Voice recognition needs the internet. Check the connection and press Speak again.",
      }[e.error];
      if (msg) { gotResult = true; el.mic.textContent = msg; speakOut(msg, "en", false); }
      // "no-speech" and "aborted" fall through to onend, which reports silence once.
    };
    recog.onend = () => {
      if (!gotResult && heardSoFar && heardSoFar.text) { submit(heardSoFar.text, heardSoFar.alts, heardSoFar.conf); return; }
      const heardNothing = listening && !gotResult;
      listening = false; updateButton(); clearTimeout(silenceTimer); clearTimeout(hardStop);
      if (heardNothing) { cue.stop(); send({ type: "no_speech" }); }
    };
    try { recog.start(); } catch { return; }
    listening = true; updateButton(); cue.listen();
    el.heard.textContent = "…";
    // Nothing heard for 8 seconds after the mic opens counts as silence. (5 s cut off people who pause
    // before speaking; 8 s is close to Chrome's own limit.)
    recog.onaudiostart = () => { silenceTimer = setTimeout(() => { if (listening && !spoke && recog) recog.stop(); }, 8000); };
  }
  let hardStop = null;
  function stopListening() {
    clearTimeout(silenceTimer);
    if (recog && listening) { listening = false; try { recog.stop(); } catch { /* already stopped */ } }
    updateButton();
  }

  // ---------- main button ----------
  function updateButton() {
    el.speak.classList.toggle("listening", listening);
    el.speak.classList.toggle("speaking", speaking && !listening);
    el.label.textContent = listening ? "Listening…" : speaking ? "Tap to talk" : "Speak";
    el.speak.setAttribute("aria-label", listening ? "Listening. Tap to stop." : "Speak");
    const cardSpeak = el.body.querySelector('[data-act="speak"]');
    if (cardSpeak) cardSpeak.textContent = listening ? L().listening : L().speak;
  }
  function setBusy(b) { el.speak.classList.toggle("busy", b); }
  el.speak.addEventListener("click", () => {
    if (listening) { gotResult = true; stopListening(); cue.stop(); return; }
    if (!started) { started = true; send({ type: "start" }); return; }
    listen();   // also interrupts a reply that is still being spoken
  });

  el.typed.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = el.input.value.trim(); if (!text) return;
    started = true; el.heard.textContent = text; el.input.value = "";
    send({ type: "utterance", text });
  });

  document.querySelectorAll(".lang button").forEach((b) => {
    b.setAttribute("aria-pressed", String(b.dataset.lang === recogLang));
    b.addEventListener("click", () => {
      recogLang = b.dataset.lang; store.set("bolpay-lang", recogLang, true);
      document.querySelectorAll(".lang button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      announce(recogLang === "hi-IN" ? "अब मैं हिंदी में सुनूँगा" : "Now listening in English");
    });
  });
  el.drop.addEventListener("change", () => send({ type: "settings", simulate_drop: el.drop.checked }));

  function announce(t) { el.sr.textContent = ""; setTimeout(() => { el.sr.textContent = t; }, 50); }

  // ---------- cards ----------
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // Card labels follow the language of the last reply, like the voice does.
  const UI = {
    en: { speak: "Speak your answer", listening: "Listening… tap to stop", yesPay: "Yes, pay", noCancel: "No, cancel",
      yes: "Yes", no: "No", confirm: "Confirm payment", newPayee: "New payee: not in your saved list", area: "Area",
      bank: "Bank name", upi: "UPI ID", check: "Check the amount", mean: "Did you mean", more: "More than you usually pay",
      which: "Which one?", cancel: "Cancel", scan: "Scan a UPI QR code", camera: "Use the camera", demo: "Run the demo scan",
      pending: "Payment pending", paid: "Paid", to: (n) => `to ${n}`, ref: (r) => `Reference ends ${r}`,
      again: "Do not pay again. I will tell you when it is confirmed.", done: "Done", pin: "Enter UPI PIN",
      amtTo: (a, n) => `₹${a} to ${n}`, clear: "Clear", del: "Delete", delLabel: "Delete last digit", keypad: "PIN keypad",
      pay: (a) => `Pay ₹${a}`, digits: (n) => `${n} ${n === 1 ? "digit" : "digits"} entered` },
    hi: { speak: "बोलकर जवाब दें", listening: "सुन रहा हूँ… रोकने के लिए दबाएँ", yesPay: "हाँ, भेजो", noCancel: "नहीं, रद्द करो",
      yes: "हाँ", no: "नहीं", confirm: "पेमेंट पक्का करें", newPayee: "नया पेयी: आपकी सूची में नहीं", area: "इलाका",
      bank: "बैंक में नाम", upi: "UPI ID", check: "रकम जाँचें", mean: "क्या आपका मतलब", more: "आम तौर से ज़्यादा रकम",
      which: "कौन सा?", cancel: "रद्द करें", scan: "UPI QR कोड स्कैन करें", camera: "कैमरा चलाएँ", demo: "डेमो स्कैन चलाएँ",
      pending: "पेमेंट पेंडिंग", paid: "भेज दिया", to: (n) => `${n} को`, ref: (r) => `रेफरेंस के आखिरी अंक ${r}`,
      again: "दोबारा मत भेजिए। पक्का होते ही बताऊँगा।", done: "ठीक है", pin: "UPI पिन डालें",
      amtTo: (a, n) => `₹${a}, ${n} को`, clear: "मिटाएँ", del: "पीछे", delLabel: "आखिरी अंक हटाएँ", keypad: "पिन कीपैड",
      pay: (a) => `₹${a} भेजें`, digits: (n) => `${n} अंक डाले गए` },
  };
  const L = () => UI[last?.lang === "hi" ? "hi" : "en"];
  // Cards cover the big Speak button, so each card that waits for an answer gets its own.
  const speakBtn = () => (Recognition ? `<button class="btn btn-plain" data-act="speak">${L().speak}</button>` : "");
  function yesNo(yes = L().yesPay, no = L().noCancel) {
    return `<div class="actions">${speakBtn()}<button class="btn btn-yes" data-act="yes">${yes}</button>
      <button class="btn btn-no" data-act="no">${no}</button></div>`;
  }

  function renderCard(card) {
    clearTimeout(pendingTimer);
    if (!card) { closeSheet(); return; }
    const t = card.type;
    let html = "";
    const u = L();
    el.body.lang = last?.lang === "hi" ? "hi" : "en";
    if (t === "confirm") {
      html = `<h2 id="sheet-title">${u.confirm}</h2>
        <p class="big-amount">₹${esc(card.amount)}</p>
        <p class="who">${esc(card.name)}</p>
        ${card.is_new ? `<p class="flag">${u.newPayee}</p>` : ""}
        <dl class="facts"><dt>${u.area}</dt><dd>${esc(card.area)}</dd><dt>${u.bank}</dt><dd>${esc(card.reg)}</dd>
          <dt>${u.upi}</dt><dd>${esc(card.upi)}</dd></dl>${yesNo()}`;
    } else if (t === "yesno") {
      html = `<h2 id="sheet-title">${card.warning ? u.check : u.mean}</h2>
        <p class="who">${esc(card.text)}</p>
        ${card.warning ? `<p class="flag">${u.more}</p>` : ""}${yesNo(u.yes, u.no)}`;
    } else if (t === "choose") {
      html = `<h2 id="sheet-title">${u.which}</h2>` + card.options.map((o) =>
        `<button class="option" data-choice="${o.index}"><span class="num">${o.index}</span><b>${esc(o.name)}</b>
          <span>${esc(o.area)} · ${esc(o.last)}</span></button>`).join("") +
        `<div class="actions">${speakBtn()}<button class="btn btn-no" data-act="cancel">${L().cancel}</button></div>`;
    } else if (t === "pin") {
      html = pinHtml(card);
    } else if (t === "scan") {
      html = `<h2 id="sheet-title">${u.scan}</h2>
        <div class="viewfinder" id="vf"><div class="qr"></div><div class="frame"></div></div>
        <div class="actions">
          ${"BarcodeDetector" in window ? `<button class="btn btn-plain" data-act="camera">${u.camera}</button>` : ""}
          <button class="btn btn-plain" data-act="demo-scan">${u.demo}</button>
          <button class="btn btn-no" data-act="cancel">${L().cancel}</button></div>`;
    } else if (t === "done" || t === "pending") {
      const pend = t === "pending";
      html = `<div class="result"><div class="tick ${pend ? "pending" : ""}" aria-hidden="true">${pend ? "…" : "✓"}</div>
        <h2 id="sheet-title">${pend ? u.pending : u.paid}</h2>
        <p class="big-amount">₹${esc(card.amount)}</p><p class="who">${esc(u.to(card.reg))}</p>
        <p>${esc(u.ref(card.ref))}</p>${pend ? `<p class="flag">${u.again}</p>` : ""}</div>
        <div class="actions"><button class="btn btn-plain" data-act="close">${u.done}</button></div>`;
      if (pend) pendingTimer = setTimeout(() => send({ type: "check_pending" }), 6000);
      else cue.ok();
    }
    el.body.innerHTML = html;
    el.sheet.hidden = false;
    document.body.style.overflow = "hidden";
    const title = $("sheet-title"); if (title) { title.tabIndex = -1; title.focus(); }
    if (t === "pin") wirePin(card);
  }

  function closeSheet() {
    stopCamera();
    el.sheet.hidden = true; el.body.innerHTML = ""; document.body.style.overflow = "";
  }

  el.body.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.choice) { stopListening(); send({ type: "choice", index: Number(b.dataset.choice) }); return; }
    const act = b.dataset.act;
    if (act === "yes" || act === "no" || act === "cancel") { stopListening(); send({ type: act }); }
    else if (act === "close") { closeSheet(); el.speak.focus(); }
    else if (act === "speak") { if (listening) { gotResult = true; stopListening(); } else listen(); }
    else if (act === "demo-scan") demoScan();
    else if (act === "camera") cameraScan();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !el.sheet.hidden && last?.card?.type !== "done") send({ type: "cancel" });
  });

  // ---------- PIN keypad ----------
  function pinHtml(card) {
    const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => `<button class="key" data-key="${d}">${d}</button>`).join("");
    const u = L();
    return `<h2 id="sheet-title">${u.pin}</h2>
      <p class="who">${esc(u.amtTo(card.amount, card.reg))}</p>
      <div class="dots" id="dots" aria-hidden="true"></div>
      <div class="keypad" role="group" aria-label="${u.keypad}">${keys}
        <button class="key wide" data-key="clear">${u.clear}</button><button class="key" data-key="0">0</button>
        <button class="key wide" data-key="back" aria-label="${u.delLabel}">${u.del}</button></div>
      <div class="actions"><button class="btn key-pay" id="pin-pay" disabled>${esc(u.pay(card.amount))}</button>
        <button class="btn btn-no" data-act="cancel">${L().cancel}</button></div>`;
  }
  function wirePin() {
    let pin = "";   // lives only in this closure; never sent, never stored
    const dots = $("dots"), pay = $("pin-pay");
    const draw = () => {
      const n = Math.max(4, pin.length > 4 ? 6 : 4);
      dots.innerHTML = Array.from({ length: n }, (_, i) => `<i class="${i < pin.length ? "on" : ""}"></i>`).join("");
      pay.disabled = !(pin.length === 4 || pin.length === 6);
    };
    draw();
    el.body.querySelector(".keypad").addEventListener("click", (e) => {
      const k = e.target.closest("[data-key]")?.dataset.key; if (!k) return;
      if (k === "clear") pin = ""; else if (k === "back") pin = pin.slice(0, -1); else if (pin.length < 6) pin += k;
      tone(520, 40, 0, "square", 0.05);
      // Announce how many digits, never which digits: someone nearby may be listening.
      announce(L().digits(pin.length));
      draw();
    });
    pay.addEventListener("click", () => { pin = ""; send({ type: "pin_ok" }); });
  }

  // ---------- QR scan ----------
  const DEMO_QR = "upi://pay?pa=verma.elec@okbank&pn=Verma%20Electricals&cu=INR";
  let cam = null, scanning = false;
  function demoScan() {
    if (scanning) return; scanning = true;
    const vf = $("vf"); if (vf) vf.classList.add("locking");
    // Rising beep as the code moves to the centre, then a lock sound.
    for (let i = 0; i < 8; i++) tone(420 + i * 90, 90, i * 0.3);
    setTimeout(() => { tone(1250, 260); scanning = false; send({ type: "scanned", qr: DEMO_QR }); }, 2600);
  }
  async function cameraScan() {
    try {
      const detector = new window.BarcodeDetector({ formats: ["qr_code"] });
      cam = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      const vf = $("vf"); vf.innerHTML = `<video playsinline muted></video><div class="frame"></div>`;
      const video = vf.querySelector("video"); video.srcObject = cam; await video.play();
      let lastBeep = 0;
      const loop = async () => {
        if (!cam) return;
        const codes = await detector.detect(video).catch(() => []);
        if (codes.length) {
          const b = codes[0].boundingBox, cx = (b.x + b.width / 2) / video.videoWidth, cy = (b.y + b.height / 2) / video.videoHeight;
          const off = Math.min(1, Math.hypot(cx - 0.5, cy - 0.5) * 2);
          if (off < 0.18) { tone(1250, 260); const qr = codes[0].rawValue; stopCamera(); send({ type: "scanned", qr }); return; }
          if (performance.now() - lastBeep > 350) { tone(1100 - off * 700, 80); lastBeep = performance.now(); }
        }
        requestAnimationFrame(loop);
      };
      loop();
    } catch { announce("The camera is not available. Running the demo scan."); demoScan(); }
  }
  function stopCamera() { if (cam) { cam.getTracks().forEach((t) => t.stop()); cam = null; } }

  // ---------- history and status ----------
  function renderHistory(rows) {
    el.history.innerHTML = rows.map((r) => `<li><span>${esc(r.name)}<small>${esc(r.area)} · ${esc(r.when)}</small></span>
      <span class="amt ${r.status === "pending" ? "pending" : ""}">₹${esc(r.amount)}${r.status === "pending" ? " pending" : ""}</span></li>`).join("");
  }
  fetch("/api/status").then((r) => r.json()).then((s) => { el.ai.textContent = s.ai; }).catch(() => { el.ai.textContent = ""; });
  if (!Recognition) {
    el.mic.textContent = "Voice input is not supported in this browser. Use Chrome or Edge, or Type instead.";
    document.querySelector(".drawer").open = true;
  }
  if (synth) synth.onvoiceschanged = () => synth.getVoices();
  send({ type: "settings", simulate_drop: false }).then(() => {
    el.reply.textContent = "Press Speak, then say who to pay and how much.";
  });
})();
