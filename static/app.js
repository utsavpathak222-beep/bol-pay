// Bol Pay front end. The server understands, decides and pays; this page listens and speaks.
// Listening: with a Sarvam key the page records and the server transcribes with the user's payee names.
// Without one (or if Sarvam fails) Chrome's own recogniser is used, hinted with the same names.
// The demo PIN goes only to /api/pin and /api/setup; it is never stored on the page or sent with speech.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = { reply: $("reply"), heard: $("heard"), speak: $("speak"), label: $("speak-label"), sheet: $("sheet"),
    body: $("sheet-body"), history: $("history"), sr: $("sr"), typed: $("typed"), input: $("typed-input"),
    network: $("network"), reset: $("reset"), ai: $("ai-status"), stt: $("stt-status"), mic: $("mic-status") };

  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode: the session lasts this visit */ } },
  };
  let session = store.get("bolpay-session");
  let recogLang = store.get("bolpay-lang") || "en-IN";
  let started = false, listening = false, speaking = false, recog = null, rec = null, gotResult = false;
  let silenceTimer = null, hardStop = null, last = null, pendingTimer = null, waitTimer = null;
  let useSarvam = false, phrasesOff = false, recorderBroken = false, userStop = false;
  let rateMul = Number(store.get("bolpay-rate")) || 1;
  // Questions the server holds open; the page asks it to cancel one left unanswered (like a UPI app's timeout).
  const WAITING = new Set(["choose", "did_you_mean", "unusual", "confirm", "await_pin", "await_balance_pin", "confirm_remove"]);

  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const Recorder = window.BolRecorder;
  const synth = window.speechSynthesis;
  const sarvamOn = () => useSarvam && Recorder?.supported && !recorderBroken;
  const canListen = () => sarvamOn() || !!Recognition;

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
  const buzz = (p) => { try { navigator.vibrate && navigator.vibrate(p); } catch { /* no vibration motor */ } };
  const cue = { listen: () => tone(880, 120), stop: () => tone(440, 120),
    ok: () => { tone(660, 120); tone(990, 200, 0.13); buzz(60); },
    bad: () => { tone(300, 160); tone(220, 240, 0.18); buzz([80, 60, 80]); } };

  // ---------- server ----------
  const OFFLINE = { reply: "I could not reach Bol Pay. Check the internet and try again. Nothing was paid.", lang: "en", listen: false, card: null };
  // After a PIN the bank may have paid even if the answer was lost, so never say "nothing was paid" then.
  const UNSURE = {
    en: "I lost the connection before the bank answered. Do not pay again. Say last payment in a minute to check.",
    hi: "बैंक का जवाब आने से पहले कनेक्शन टूट गया। दोबारा मत भेजिए। एक मिनट बाद पिछला पेमेंट पूछिए।" };
  const unsure = () => { const lang = last?.lang === "hi" ? "hi" : "en"; return { reply: UNSURE[lang], lang, listen: false, card: null }; };
  async function post(path, payload, raw) {
    setBusy(true);
    try {
      const res = await fetch(path, raw ? { method: "POST", headers: { "X-Session": session || "" }, body: payload } :
        { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      if (!res.ok) throw new Error(res.status);
      const data = await res.json();
      if (data.session) { session = data.session; store.set("bolpay-session", session); }
      return data;
    } catch { return null; } finally { setBusy(false); }
  }
  async function send(event) { render((await post("/api/turn", { session, event })) || OFFLINE); }

  function render(data) {
    last = data;
    clearTimeout(waitTimer);
    if (WAITING.has(data.state)) waitTimer = setTimeout(() => send({ type: "timeout" }), 150000);
    if (data.rate) setRate(data.rate === "slower" ? rateMul - 0.2 : rateMul + 0.25);
    el.reply.textContent = data.reply || "";
    el.reply.lang = data.lang === "hi" ? "hi" : "en";
    if (data.history) renderHistory(data.history);
    renderCard(data.card);
    const t = data.card?.type;
    const keypad = t === "pin" || t === "setup";
    speakOut(data.reply, data.lang, data.slow, () => { if (data.listen && !keypad) listen(); });
  }

  // ---------- speech out ----------
  function pickVoice(lang) {
    const voices = synth ? synth.getVoices() : [];
    const want = lang === "hi" ? ["hi-IN", "hi"] : ["en-IN", "en-GB", "en"];
    for (const w of want) { const v = voices.find((x) => x.lang.replace("_", "-").startsWith(w)); if (v) return v; }
    return null;
  }
  let stopSpeaking = () => {};
  function speakOut(text, lang, slow, after) {
    if (!synth || !text) { after && after(); return; }
    synth.cancel();
    // Chrome cuts off long utterances (~15 s) and then never fires onend, so speak sentence by sentence.
    const parts = text.match(/[^.?!।]+[.?!।]?/g)?.map((x) => x.trim()).filter(Boolean) || [text];
    const v = pickVoice(lang);
    let done = false, guard = null, next = 0;
    const finish = () => {
      if (done) return; done = true; clearTimeout(guard);
      // Wait until the voice has really stopped, then a short gap, so the mic does not hear our own voice.
      const t0 = Date.now();
      const wait = () => {
        if (synth.speaking && Date.now() - t0 < 15000) { setTimeout(wait, 200); return; }
        speaking = false; updateButton();
        if (after) setTimeout(after, 350);
      };
      wait();
    };
    const sayPart = (i) => {
      if (done || i < next) return;      // a late "end" event for a sentence already moved past
      next = i + 1;
      if (i >= parts.length) { finish(); return; }
      const u = new SpeechSynthesisUtterance(parts[i]);
      u.lang = lang === "hi" ? "hi-IN" : "en-IN";
      if (v) u.voice = v;
      u.rate = Math.min(2, (slow ? 0.72 : 0.95) * rateMul);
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

  // ---------- speech in ----------
  function micError(name) {
    const msg = {
      NotAllowedError: "Microphone permission is off. Allow it for this site in Chrome, or use Type instead.",
      "not-allowed": "Microphone permission is off. Allow it for this site in Chrome, or use Type instead.",
      "service-not-allowed": "Microphone permission is off. Allow it for this site in Chrome, or use Type instead.",
      NotFoundError: "No microphone found. Plug one in, or use Type instead.",
      "audio-capture": "No microphone found. Plug one in, or use Type instead.",
      network: "Voice recognition needs the internet. Check the connection and press Speak again.",
    }[name];
    if (msg) { el.mic.textContent = msg; speakOut(msg, "en", false); }
    return !!msg;
  }

  function listen() {
    if (listening) return;
    if (!canListen()) { if (el.sheet.hidden) { $("type-drawer").open = true; el.input.focus(); } return; }
    stopSpeaking();
    userStop = false;
    if (sarvamOn()) listenSarvam(); else listenBrowser();
  }
  // Tapping while listening means "I have finished": send what was heard; if nothing was, just stop.
  function finishTurn() {
    userStop = true;
    clearTimeout(silenceTimer);
    if (rec) rec.stop();
    if (recog) { try { recog.stop(); } catch { /* already stopped */ } }
  }

  // Sarvam path: record here, transcribe on the server with this user's payee names.
  async function listenSarvam() {
    gotResult = false;
    rec = Recorder.record({ onSpeech: () => { el.heard.textContent = "…"; } });
    listening = true; updateButton(); cue.listen(); el.heard.textContent = "…";
    let res;
    try { res = await rec.done; } catch (e) {
      listening = false; updateButton(); rec = null;
      if (e?.name === "NoAudio") recorderBroken = true;   // this browser's audio engine stalls: use its recogniser
      micError(e?.name) || listenBrowser();
      return;
    }
    const cancelled = gotResult;
    listening = false; rec = null; updateButton();
    if (cancelled) return;
    if (!res.spoke) { cue.stop(); if (!userStop) send({ type: "no_speech" }); return; }
    cue.stop(); el.heard.textContent = "…";
    const data = await post("/api/listen", res.wav, true);
    if (!data) { render(OFFLINE); return; }
    if (data.fallback) {
      // Key missing: stop trying Sarvam. Service failed: use the browser recogniser for this turn only.
      if (data.why === "key not set") { useSarvam = false; showStt(); }
      el.mic.textContent = "Sarvam did not answer, so the browser's recogniser is listening. Please say it again.";
      listenBrowser();
      return;
    }
    el.heard.textContent = data.heard || "(nothing)";
    render(data);
  }

  // Browser path: Chrome Web Speech, told the payee names where Chrome supports phrase hints.
  function listenBrowser() {
    if (!Recognition) { el.input.focus(); return; }
    recog = new Recognition();
    recog.lang = recogLang; recog.interimResults = true; recog.maxAlternatives = 3; recog.continuous = false;
    const hints = last?.hints || [];
    if (!phrasesOff && hints.length && "phrases" in recog && window.SpeechRecognitionPhrase) {
      try { recog.phrases = hints.map((h) => new window.SpeechRecognitionPhrase(h, 5.0)); } catch { phrasesOff = true; }
    }
    gotResult = false;
    let spoke = false, heardSoFar = null, retry = false;
    const submit = (text, alts, conf) => {
      if (gotResult || !text) return;
      gotResult = true; stopListening();
      send({ type: "utterance", text, alternatives: alts, confidence: conf });
    };
    recog.onresult = (e) => {
      // Rebuild from all results: Chrome sometimes ends without marking a result final,
      // so keep the latest text and submit it on end instead of treating it as silence.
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
      if (e.error === "phrases-not-supported") { phrasesOff = true; retry = true; gotResult = true; return; }
      if (micError(e.error)) gotResult = true;
      // "no-speech" and "aborted" fall through to onend, which reports silence once.
    };
    recog.onend = () => {
      if (retry) { listening = false; listenBrowser(); return; }
      if (!gotResult && heardSoFar && heardSoFar.text) { submit(heardSoFar.text, heardSoFar.alts, heardSoFar.conf); return; }
      const heardNothing = listening && !gotResult;
      listening = false; updateButton(); clearTimeout(silenceTimer); clearTimeout(hardStop);
      if (heardNothing) { cue.stop(); if (!userStop) send({ type: "no_speech" }); }
    };
    // Nothing heard for 8 seconds after the mic opens counts as silence.
    recog.onaudiostart = () => { silenceTimer = setTimeout(() => { if (listening && !spoke && recog) recog.stop(); }, 8000); };
    try { recog.start(); } catch { return; }
    listening = true; updateButton(); cue.listen();
    el.heard.textContent = "…";
  }

  function stopListening() {
    clearTimeout(silenceTimer);
    if (rec) { rec.stop(); }
    if (recog && listening) { try { recog.stop(); } catch { /* already stopped */ } }
    listening = false;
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
    if (listening) { finishTurn(); return; }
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
      recogLang = b.dataset.lang; store.set("bolpay-lang", recogLang);
      document.querySelectorAll(".lang button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      announce(recogLang === "hi-IN" ? "अब मैं हिंदी में सुनूँगा" : "Now listening in English");
    });
  });
  el.network.addEventListener("change", () => send({ type: "settings", network: el.network.value }));
  // Voice speed: many screen-reader users listen fast; "speak slower" / "tez bolo" also change it.
  function setRate(v) {
    rateMul = Math.round(Math.max(0.6, Math.min(1.8, v)) * 100) / 100;
    store.set("bolpay-rate", String(rateMul));
    const sel = $("rate"); if (sel) sel.value = [...sel.options].reduce((a, o) =>
      Math.abs(o.value - rateMul) < Math.abs(a - rateMul) ? o.value : a, sel.options[0].value);
  }
  setRate(rateMul);
  $("rate").addEventListener("change", (e) => { setRate(Number(e.target.value)); speakOut(L().speedNow, last?.lang, false); });
  el.reset.addEventListener("click", async () => {
    if (!confirm("Delete this device's demo account, payees and payments, and start again?")) return;
    started = true; el.network.value = "ok";
    render((await post("/api/reset", { session })) || OFFLINE);
  });

  function announce(t) { el.sr.textContent = ""; setTimeout(() => { el.sr.textContent = t; }, 50); }

  // ---------- cards ----------
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // Card labels follow the language of the last reply, like the voice does.
  const UI = {
    en: { speak: "Speak your answer", listening: "Listening… tap to stop", yesPay: "Yes, pay", noCancel: "No, cancel",
      yes: "Yes", no: "No", confirm: "Confirm payment", removeQ: "Remove this payee?", yesRemove: "Yes, remove",
      balTitle: "Check your balance", balSub: "Enter your demo PIN, as in any UPI app.", checkBal: "Check balance", newPayee: "New payee: not in your saved list", area: "Area",
      bank: "Name at the bank", upi: "UPI ID", check: "Check the amount", mean: "Did you mean", more: "More than you usually pay",
      unverified: "The bank could not confirm this name. Pay only if you trust this code.",
      which: "Which one?", cancel: "Cancel", scan: "Scan a UPI QR code", addScan: "Add a payee",
      addHint: "Scan their UPI QR code, or say their UPI ID, for example priya dot sharma at okbank.",
      camera: "Use the camera", photo: "Choose a photo of the code", demo: "Run the demo scan",
      pending: "Payment pending", paid: "Paid", reversed: "Payment failed, money returned", to: (n) => `to ${n}`,
      ref: (r) => `Reference ends ${r}`, balance: (b) => `Demo balance ₹${b}`,
      again: "Do not pay again. I will tell you when it is confirmed.", done: "Done", pin: "Enter your demo PIN",
      amtTo: (a, n) => `₹${a} to ${n}`, clear: "Clear", del: "Delete", delLabel: "Delete last digit", keypad: "PIN keypad",
      pay: (a) => `Pay ₹${a}`, digits: (n) => `${n} ${n === 1 ? "digit" : "digits"} entered`,
      setup: "Set up your demo account", setupNote: "Choose a 4-digit demo PIN. Do not use your real UPI PIN.",
      speedNow: "This is how fast I will speak.",
      setupAgain: "Enter the same 4 digits again.", next: "Next", save: "Save PIN", noCode: "No QR code found in that photo." },
    hi: { speak: "बोलकर जवाब दें", listening: "सुन रहा हूँ… रोकने के लिए दबाएँ", yesPay: "हाँ, भेजो", noCancel: "नहीं, रद्द करो",
      yes: "हाँ", no: "नहीं", confirm: "पेमेंट पक्का करें", removeQ: "यह पेयी हटाएँ?", yesRemove: "हाँ, हटाओ",
      balTitle: "बैलेंस देखें", balSub: "डेमो पिन डालिए, जैसे हर यूपीआई ऐप में।", checkBal: "बैलेंस देखें", newPayee: "नया पेयी: आपकी सूची में नहीं", area: "इलाका",
      bank: "बैंक में नाम", upi: "UPI ID", check: "रकम जाँचें", mean: "क्या आपका मतलब", more: "आम तौर से ज़्यादा रकम",
      unverified: "बैंक यह नाम पक्का नहीं कर पाया। भरोसा हो तभी भेजें।",
      which: "कौन सा?", cancel: "रद्द करें", scan: "UPI QR कोड स्कैन करें", addScan: "पेयी जोड़ें",
      addHint: "उनका UPI QR कोड स्कैन करें, या UPI ID बोलें, जैसे priya dot sharma at okbank.",
      camera: "कैमरा चलाएँ", photo: "कोड की फोटो चुनें", demo: "डेमो स्कैन चलाएँ",
      pending: "पेमेंट पेंडिंग", paid: "भेज दिया", reversed: "पेमेंट नहीं हुआ, पैसे वापस", to: (n) => `${n} को`,
      ref: (r) => `रेफरेंस के आखिरी अंक ${r}`, balance: (b) => `डेमो बैलेंस ₹${b}`,
      again: "दोबारा मत भेजिए। पक्का होते ही बताऊँगा।", done: "ठीक है", pin: "डेमो पिन डालें",
      amtTo: (a, n) => `₹${a}, ${n} को`, clear: "मिटाएँ", del: "पीछे", delLabel: "आखिरी अंक हटाएँ", keypad: "पिन कीपैड",
      pay: (a) => `₹${a} भेजें`, digits: (n) => `${n} अंक डाले गए`,
      setup: "डेमो खाता बनाएँ", setupNote: "4 अंकों का डेमो पिन चुनें। अपना असली UPI पिन मत डालिए।",
      speedNow: "मैं इतनी तेज़ी से बोलूँगा।",
      setupAgain: "वही 4 अंक फिर से डालें।", next: "आगे", save: "पिन सेव करें", noCode: "इस फोटो में QR कोड नहीं मिला।" },
  };
  const L = () => UI[last?.lang === "hi" ? "hi" : "en"];
  // Cards cover the big Speak button, so each card that waits for an answer gets its own.
  const speakBtn = () => (canListen() ? `<button class="btn btn-plain" data-act="speak">${L().speak}</button>` : "");
  function yesNo(yes = L().yesPay, no = L().noCancel) {
    return `<div class="actions">${speakBtn()}<button class="btn btn-yes" data-act="yes">${yes}</button>
      <button class="btn btn-no" data-act="no">${no}</button></div>`;
  }

  function renderCard(card) {
    clearTimeout(pendingTimer);
    if (!card) { closeSheet(); return; }
    stopCamera();
    const t = card.type;
    let html = "";
    const u = L();
    el.body.lang = last?.lang === "hi" ? "hi" : "en";
    if (t === "confirm") {
      html = `<h2 id="sheet-title">${u.confirm}</h2>
        <p class="big-amount">₹${esc(card.amount)}</p>
        <p class="who">${esc(card.name)}</p>
        ${card.verified === false ? `<p class="flag">${u.unverified}</p>` : card.is_new ? `<p class="flag">${u.newPayee}</p>` : ""}
        <dl class="facts"><dt>${u.area}</dt><dd>${esc(card.area)}</dd><dt>${u.bank}</dt><dd>${esc(card.reg)}</dd>
          <dt>${u.upi}</dt><dd>${esc(card.upi)}</dd></dl>${yesNo()}`;
    } else if (t === "yesno") {
      html = `<h2 id="sheet-title">${card.remove ? u.removeQ : card.warning ? u.check : u.mean}</h2>
        <p class="who">${esc(card.text)}</p>
        ${card.warning ? `<p class="flag">${u.more}</p>` : ""}${card.remove ? yesNo(u.yesRemove, u.no) : yesNo(u.yes, u.no)}`;
    } else if (t === "choose") {
      html = `<h2 id="sheet-title">${u.which}</h2>` + card.options.map((o) =>
        `<button class="option" data-choice="${o.index}"><span class="num">${o.index}</span><b>${esc(o.name)}</b>
          <span>${esc(o.area)} · ${esc(o.last)}</span></button>`).join("") +
        `<div class="actions">${speakBtn()}<button class="btn btn-no" data-act="cancel">${u.cancel}</button></div>`;
    } else if (t === "pin" && card.mode === "balance") {
      html = keypadHtml(u.balTitle, u.balSub, card.error, u.checkBal);
    } else if (t === "pin") {
      html = keypadHtml(u.pin, esc(u.amtTo(card.amount, card.reg)), card.error, esc(u.pay(card.amount)));
    } else if (t === "setup") {
      html = keypadHtml(u.setup, u.setupNote, last?.state === "setup" && /match|अलग/.test(last.reply || "") ? last.reply : "", u.next);
    } else if (t === "scan") {
      const add = card.mode === "add";
      html = `<h2 id="sheet-title">${add ? u.addScan : u.scan}</h2>${add ? `<p class="who">${u.addHint}</p>` : ""}
        <div class="viewfinder" id="vf"><div class="qr"></div><div class="frame"></div></div>
        <div class="actions">${add ? speakBtn() : ""}
          <button class="btn btn-plain" data-act="camera">${u.camera}</button>
          <label class="btn btn-plain file-btn">${u.photo}<input type="file" accept="image/*" capture="environment" id="qr-photo"></label>
          <button class="btn btn-plain" data-act="demo-scan">${u.demo}</button>
          <button class="btn btn-no" data-act="cancel">${u.cancel}</button></div>`;
    } else if (t === "done" || t === "pending" || t === "reversed") {
      const pend = t === "pending", rev = t === "reversed";
      html = `<div class="result"><div class="tick ${pend ? "pending" : rev ? "failed" : ""}" aria-hidden="true">${pend ? "…" : rev ? "↩" : "✓"}</div>
        <h2 id="sheet-title">${pend ? u.pending : rev ? u.reversed : u.paid}</h2>
        <p class="big-amount">₹${esc(card.amount)}</p><p class="who">${esc(u.to(card.reg))}</p>
        <p>${esc(u.ref(card.ref))}</p>${card.balance ? `<p>${esc(u.balance(card.balance))}</p>` : ""}
        ${pend ? `<p class="flag">${u.again}</p>` : ""}</div>
        <div class="actions">${card.save ? speakBtn() : ""}<button class="btn btn-plain" data-act="close">${u.done}</button></div>`;
      if (pend) pendingTimer = setTimeout(() => send({ type: "check_pending" }), 6000);
      else if (rev) cue.bad(); else cue.ok();
    }
    el.body.innerHTML = html;
    el.sheet.hidden = false;
    setBehind(true);
    document.body.style.overflow = "hidden";
    const title = $("sheet-title"); if (title) { title.tabIndex = -1; title.focus(); }
    if (t === "pin") wireKeypad((pin) => post("/api/pin", { session, pin })
      .then((d) => render(d || (card.mode === "balance" ? OFFLINE : unsure()))), card.error);
    if (t === "setup") wireSetup();
    if (t === "scan") $("qr-photo").addEventListener("change", photoScan);
  }

  // While a card is open, a screen reader must not wander to the page behind it (aria-modal alone is not
  // honoured by every reader), so everything outside the card is made inert.
  function setBehind(on) {
    for (const n of document.body.children) if (n !== el.sheet && n.id !== "sr" && n.tagName !== "SCRIPT") n.inert = on;   // #sr keeps announcing
  }
  function closeSheet() {
    stopCamera();
    const a = document.activeElement;
    const hadFocus = !a || a === document.body || el.sheet.contains(a);
    setBehind(false);
    el.sheet.hidden = true; el.body.innerHTML = ""; document.body.style.overflow = "";
    if (hadFocus) el.speak.focus();     // never leave a screen reader on a card that has gone
  }

  el.body.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.choice) { stopListening(); send({ type: "choice", index: Number(b.dataset.choice) }); return; }
    const act = b.dataset.act;
    if (act === "yes" || act === "no" || act === "cancel") { gotResult = true; stopListening(); send({ type: act }); }
    else if (act === "close") {
      gotResult = true; stopListening(); closeSheet(); el.speak.focus();
      if (last?.state === "offer_save") send({ type: "no" });   // closing the card means "do not save"
    }
    else if (act === "speak") { if (listening) finishTurn(); else listen(); }
    else if (act === "demo-scan") demoScan();
    else if (act === "camera") cameraScan();
  });
  document.addEventListener("keydown", (e) => {
    const t = last?.card?.type;
    if (e.key === "Escape" && !el.sheet.hidden && !["done", "pending", "reversed", "setup"].includes(t)) send({ type: "cancel" });
  });

  // ---------- PIN keypad (payment and set-up) ----------
  function keypadHtml(title, sub, error, action) {
    const u = L();
    const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => `<button class="key" data-key="${d}">${d}</button>`).join("");
    const cancel = last?.card?.type === "pin" ? `<button class="btn btn-no" data-act="cancel">${u.cancel}</button>` : "";
    return `<h2 id="sheet-title">${title}</h2>
      <p class="who" id="pin-sub">${sub}</p>
      <p class="flag" id="pin-error" role="alert" ${error ? "" : "hidden"}>${esc(error)}</p>
      <div class="dots" id="dots" aria-hidden="true"></div>
      <div class="keypad" role="group" aria-label="${u.keypad}">${keys}
        <button class="key wide" data-key="clear">${u.clear}</button><button class="key" data-key="0">0</button>
        <button class="key wide" data-key="back" aria-label="${u.delLabel}">${u.del}</button></div>
      <div class="actions"><button class="btn key-pay" id="pin-pay" disabled>${action}</button>${cancel}</div>`;
  }
  // onDone(pin) gets the digits once; they live only in this closure until then.
  function wireKeypad(onDone, error) {
    let pin = "";
    const dots = $("dots"), pay = $("pin-pay");
    const draw = () => {
      dots.innerHTML = Array.from({ length: 4 }, (_, i) => `<i class="${i < pin.length ? "on" : ""}"></i>`).join("");
      pay.disabled = pin.length !== 4;
    };
    draw();
    if (error) { cue.bad(); }
    el.body.querySelector(".keypad").addEventListener("click", (e) => {
      const k = e.target.closest("[data-key]")?.dataset.key; if (!k) return;
      if (k === "clear") pin = ""; else if (k === "back") pin = pin.slice(0, -1); else if (pin.length < 4) pin += k;
      tone(520, 40, 0, "square", 0.05);
      // Announce how many digits, never which digits: someone nearby may be listening.
      announce(L().digits(pin.length));
      draw();
      if (pin.length === 4) pay.focus();
    });
    pay.addEventListener("click", () => { const p = pin; pin = ""; draw(); pay.disabled = true; onDone(p); });
    return { reset: () => { pin = ""; draw(); } };
  }
  function wireSetup() {
    let first = null;
    const pad = wireKeypad((p) => {
      if (first === null) {
        first = p; pad.reset();
        $("pin-sub").textContent = L().setupAgain; $("pin-error").hidden = true; $("pin-pay").textContent = L().save;
        speakOut(L().setupAgain, last?.lang, false);
        return;
      }
      const a = first; first = null;
      post("/api/setup", { session, pin: a, confirm: p }).then((d) => render(d || OFFLINE));
    });
  }

  // ---------- QR scan ----------
  const DEMO_QR = "upi://pay?pa=verma.elec@okbank&pn=Verma%20Electricals&cu=INR";
  let cam = null, scanning = false;
  function demoScan() {
    if (scanning) return; scanning = true;
    gotResult = true; stopListening();
    const vf = $("vf"); if (vf) vf.classList.add("locking");
    // Rising beep as the code moves to the centre, then a lock sound.
    for (let i = 0; i < 8; i++) tone(420 + i * 90, 90, i * 0.3);
    setTimeout(() => { tone(1250, 260); scanning = false; send({ type: "scanned", qr: DEMO_QR }); }, 2600);
  }
  // BarcodeDetector where the browser has it (Android Chrome); jsQR everywhere else (desktop Chrome on Windows).
  let detector = null;
  function findQr(source, w, h) {
    if (detector) return detector.detect(source).then((c) => c[0] && { raw: c[0].rawValue, box: c[0].boundingBox });
    if (!window.jsQR) return Promise.resolve(null);
    const cv = findQr.cv || (findQr.cv = document.createElement("canvas"));
    const scale = Math.min(1, 640 / Math.max(w, h));
    cv.width = Math.round(w * scale); cv.height = Math.round(h * scale);
    const g = cv.getContext("2d", { willReadFrequently: true });
    g.drawImage(source, 0, 0, cv.width, cv.height);
    const code = window.jsQR(g.getImageData(0, 0, cv.width, cv.height).data, cv.width, cv.height);
    if (!code) return Promise.resolve(null);
    const xs = [code.location.topLeftCorner.x, code.location.bottomRightCorner.x], ys = [code.location.topLeftCorner.y, code.location.bottomRightCorner.y];
    return Promise.resolve({ raw: code.data, box: { x: Math.min(...xs) / scale, y: Math.min(...ys) / scale,
      width: Math.abs(xs[1] - xs[0]) / scale, height: Math.abs(ys[1] - ys[0]) / scale } });
  }
  function setupDetector() {
    try { if ("BarcodeDetector" in window) detector = new window.BarcodeDetector({ formats: ["qr_code"] }); } catch { detector = null; }
  }
  async function cameraScan() {
    gotResult = true; stopListening();
    setupDetector();
    try {
      cam = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      const vf = $("vf"); vf.innerHTML = `<video playsinline muted></video><div class="frame"></div>`;
      const video = vf.querySelector("video"); video.srcObject = cam; await video.play();
      let lastBeep = 0;
      const loop = async () => {
        if (!cam) return;
        const code = await findQr(video, video.videoWidth, video.videoHeight).catch(() => null);
        if (code) {
          const b = code.box, cx = (b.x + b.width / 2) / video.videoWidth, cy = (b.y + b.height / 2) / video.videoHeight;
          const off = Math.min(1, Math.hypot(cx - 0.5, cy - 0.5) * 2);
          // Beeps rise as the code nears the centre, so a blind user can aim the phone by ear.
          if (off < 0.25) { tone(1250, 260); stopCamera(); send({ type: "scanned", qr: code.raw }); return; }
          if (performance.now() - lastBeep > 350) { tone(1100 - off * 700, 80); lastBeep = performance.now(); }
        }
        setTimeout(() => requestAnimationFrame(loop), detector ? 0 : 120);
      };
      loop();
    } catch { announce("The camera is not available. Choose a photo of the code, or run the demo scan."); }
  }
  async function photoScan(e) {
    const f = e.target.files?.[0]; if (!f) return;
    setupDetector();
    try {
      const img = await createImageBitmap(f);
      const code = await findQr(img, img.width, img.height);
      if (code) { tone(1250, 260); send({ type: "scanned", qr: code.raw }); return; }
    } catch { /* unreadable image */ }
    announce(L().noCode); speakOut(L().noCode, last?.lang, false);
  }
  function stopCamera() { if (cam) { cam.getTracks().forEach((t) => t.stop()); cam = null; } }

  // ---------- history and status ----------
  function renderHistory(rows) {
    const label = { pending: " pending", reversed: " returned" };
    el.history.innerHTML = rows.map((r) => `<li><span>${esc(r.name)}<small>${esc(r.area)} · ${esc(r.when)}</small></span>
      <span class="amt ${r.status !== "success" ? "pending" : ""}">₹${esc(r.amount)}${label[r.status] || ""}</span></li>`).join("");
  }
  function showStt() {
    el.stt.textContent = useSarvam ? "Speech: Sarvam, told your payee names" :
      Recognition ? "Speech: the browser's recogniser (Sarvam key not set)" : "";
  }
  fetch("/api/status").then((r) => r.json()).then((s) => {
    el.ai.textContent = s.ai; useSarvam = !!s.stt_key_set; showStt();
    // The brief asks that a missing key is visible on the main screen, not only in Settings.
    if (!s.stt_key_set) { $("key-note").textContent = "Sarvam key not set: using the browser's speech recogniser."; $("key-note").hidden = false; }
  }).catch(() => { el.ai.textContent = ""; });
  if (!Recognition && !Recorder?.supported) {
    el.mic.textContent = "Voice input is not supported in this browser. Use Chrome or Edge, or Type instead.";
    $("type-drawer").open = true;
  }
  if (synth) synth.onvoiceschanged = () => synth.getVoices();
  // The app speaks every reply itself, so a screen reader should not read the same text a second time.
  if (synth) el.reply.setAttribute("aria-live", "off");
  post("/api/turn", { session, event: { type: "settings", network: "ok" } }).then((d) => {
    if (d && d.card?.type === "setup") { render(d); return; }   // first run: show the PIN set-up at once
    if (d) { last = d; if (d.history) renderHistory(d.history); }
    el.reply.textContent = "Press Speak, then say who to pay and how much.";
  });
})();
