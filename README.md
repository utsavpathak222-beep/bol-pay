# Bol Pay

Pay by UPI by speaking. A voice-first app for blind and low-vision people in India, built for the
India Runs on Voice hackathon (theme: Everyday access for all).

You say "Sharma General Store ko 250 rupaye bhejo". Bol Pay finds the payee in your own saved list,
asks which one if two shops share a name, reads back the name the bank has for that UPI ID and the amount
in words and digits, and waits for your yes. Then you enter your PIN, the bank checks it, and Bol Pay tells
you what happened: paid with your balance left, a wrong PIN with tries left, not enough money, or a payment
that timed out and later went through or came back.

**Demo:** payments run against a test bank inside the app, with demo money. No real bank is connected and no
real money moves. Use a demo PIN, never your real UPI PIN.

Live demo: https://bol-pay-321232997426.asia-south1.run.app (Chrome or Edge, allow the microphone).

## Run it

```
docker compose up --build
```

Open http://localhost:8000 in Chrome or Edge, press **Speak**, and allow the microphone.
No keys are needed: the main screen says "Sarvam key not set" and Chrome's own recogniser listens instead.
Without a mic, open **Type instead**.

First run: Bol Pay asks you to choose a 4-digit demo PIN (entered twice) and opens a demo account with
25,000 rupees of demo money and 8 sample payees, so you can try it at once.

## What you can do by voice

- **Pay a saved payee**, in English, Hindi or Hinglish: "Gupta Dairy ko saath rupaye bhejo", "pay Raju 90",
  "dhai sau" (250), "two fifty", "₹2,500". Nicknames work ("doodhwala", "Sharma ji ki dukaan").
- **Two payees with one name:** it lists both with their area and when you last paid; you say "the second one"
  or "Saket wala".
- **Names it is not sure of:** it never guesses. "Sunil" when you saved "Anil Kumar" gets "Did you mean Anil Kumar?".
  A phrase that matches nobody gets "I heard ... That is not one of your payees", so you know what it heard.
- **Pay a mobile number:** "pay 98765 43210 500". UPI's number mapper turns it into a UPI ID and the bank's
  name is read back, as for anyone new.
- **Pay someone new:** say their UPI ID ("priya dot sharma at okbank") or say "scan code" and scan their UPI QR.
  The bank's name for that UPI ID is read out before you confirm. A QR whose UPI ID the bank cannot confirm is
  flagged: "The bank could not confirm this name. Pay only if you trust this code."
- **Save them afterwards:** "Do you want to save Priya Sharma? Say a short name". Or say "add payee" any time.
  "Remove Raju" removes a payee after a yes.
- **Ask about your money:** "kitna paisa hai" / "what is my balance" (needs the PIN, as in every UPI app),
  "last 3 payments", "how much did I pay Gupta Dairy this month".
- **After a payment:** "read the reference" reads the full reference number slowly, digit by digit;
  "payment not received" raises a complaint with the bank and reads out its number.
- **Safety:** every payment is read back and needs a yes; an amount over 3 times your usual for that payee needs a
  second yes; "stop", "cancel" or "ruko" cancels at any step before the PIN and says nothing was paid (a payment already with the bank cannot be
  cancelled, and Bol Pay says so); "repeat" repeats slowly. "No, pay 40" or "pay Anil instead" at a question
  changes the request instead of being taken as a yes.
  A question or PIN screen left open for about 2.5 minutes is cancelled. If the connection drops after the PIN,
  Bol Pay says "do not pay again" instead of guessing whether the money went.
- **Voice:** "speak slower" / "tez bolo", or Settings > Voice speed. Tap the Speak button again when you finish
  speaking to send at once; otherwise it sends after a short pause. Results also vibrate on a phone.
  Space bar works as the Speak button on a keyboard. While Bol Pay listens, the bars on the button follow your voice.
- **Screen:** "Pay again" shortcuts for recent payees (one tap starts the same voice flow), a step bar on every
  payment card (Who, Check, PIN, Done), a receipt after each payment, and a passbook-style payment list.
  Built for low vision: Atkinson Hyperlegible type, large targets, light and dark themes, reduced motion respected.
- **QR scanning by ear:** beeps rise as the code nears the centre of the camera, then a lock sound. Works with
  the phone camera (barcode detection), the laptop camera (jsQR), or a photo of the code.
- **Bank results spoken:** paid (with balance), wrong PIN (tries left, locked after 3), not enough balance,
  over the 1 lakh per payment or per day limit, unknown UPI ID, and timeouts (Settings > Bank network):
  pending with "do not pay again", then confirmed or money returned.

## How it works

| Part | What |
|---|---|
| Listening | With `SARVAM_API_KEY`: the page records the turn (16 kHz WAV, stops on 1.2 s of quiet) and the server sends it to Sarvam Saaras v4 with up to 50 "keyterms": this user's payee names and nicknames in Latin and Devanagari. Without a key, or if Sarvam fails: Chrome's Web Speech API. The app offers it the same names as phrase hints, but Chrome's online recogniser currently rejects them (`phrases-not-supported`), so the app retries without |
| Speaking | The browser's speech synthesis, Indian English or Hindi voice, sentence by sentence |
| Conversation | A Python state machine (`app/dialogue.py`); endpoints `POST /api/turn`, `/api/listen`, `/api/pin`, `/api/setup` |
| Understanding | Built-in parser for amounts, intents, UPI IDs and names in three scripts (`app/parser.py`). Payee matching compares names by sound across Latin and Devanagari (`app/translit.py`, `app/matcher.py`) and only accepts a payee that clearly beats the next one |
| Payments | `app/rail/`: a `PaymentRail` interface (check UPI ID, pay, check status, balance) and `SandboxBank`, a test bank that follows UPI's steps and failure codes. A partner bank's API replaces it later (`app/rail/partner.py` explains how) |
| PIN | Sent only to `/api/pin`, checked by the bank against a salted hash (PBKDF2), never logged or kept on the page. A real launch uses NPCI's secure PIN screen at the user's bank instead |
| Data | SQLite in a Docker volume: payees, payments and demo bank accounts per device. Inactive demo accounts are cleared after 14 days |
| Optional AI | With `GEMINI_API_KEY`, Gemini is asked only when the built-in parser finds neither who nor how much |

**Why a test bank and not real UPI:** NPCI's UPI rules (Consolidated Circular, 18 Sep 2026, clause 7.9) do not
allow person-to-person "intent" payments, so an app cannot hand the payment to GPay or PhonePe. Moving real money
needs a licensed UPI app provider with a sponsor bank. The bank-facing code sits behind one interface so that
swap does not touch the voice flow.

**If a service gets costly or stops:** without Sarvam, Chrome's recogniser takes over (less accurate on names,
see the eval below); without Gemini, the built-in parser handles the core flow. Nothing needs a key to start.

## Speech accuracy

`eval/` measures it on real audio instead of trusting it: 44 phrases (English, Hindi, Hinglish, and 4 names that
are not saved payees), two Indian neural voices per language, clean and with background noise (176 clips).

| Engine | Right payee and amount | Asked again | Wrong |
|---|---|---|---|
| Sarvam with this user's payee names | 170 / 176 (97%) | 4 | 2 |
| Sarvam without names | 164 / 176 (93%) | 10 | 2 |

The audio is synthetic, and some parser fixes came from misses in this same set, so treat these as a check, not
a field result. Details and limits: [eval/results.md](eval/results.md).

## Tests

```
uv sync
uv run pytest
```

124 tests cover amounts in three scripts, intents, cross-script payee matching, the full conversation
  (including corrections mid-question and odd answers),
the test bank (every failure code, limits, PIN lock, timeout and reversal) and the API, including "starts with
no keys", Sarvam failing and malformed or oversized requests.

## Built with Wispr Flow

Bol Pay was built by voice as well as for voice. I used Wispr Flow to dictate the requirements, the prompts
to my AI coding tool (Claude Code) and the first drafts of this README and the pitch deck, then edited them.
The demo video shows one prompt being dictated this way.

## Compared with UPI apps today

| | GPay / PhonePe / Paytm / BHIM | Hello! UPI (NPCI) | Bol Pay |
|---|---|---|---|
| Pay saved contact, mobile number, UPI ID, QR | Yes, by screen | By voice in some apps | By voice, in English, Hindi or Hinglish |
| Bank name read back before paying | Shown on screen | Varies | Spoken, with amount in words and digits |
| Sound-alike or duplicate payee names | Up to the user | Not documented | Asks which one, never guesses |
| QR scan without seeing the screen | No | No | Rising beeps guide the camera |
| PIN | Typed | Typed | Typed on a keypad that announces only the digit count |
| Balance, history, reference, complaint | By screen | Varies by app | By voice |
| Not built here | Bills, recharges, UPI Lite, AutoPay, collect requests, multiple bank accounts | | Out of scope for this prototype |

## Optional keys

Copy `.env.example` to `.env` and set `SARVAM_API_KEY` (speech) and/or `GEMINI_API_KEY`. Never commit `.env`.

`docker compose up` needs none of these. Every variable the app reads:

| Variable | Needed? | Default | What it does |
|---|---|---|---|
| `SARVAM_API_KEY` | Optional | not set | Sarvam speech recognition with your payee names. Not set: the browser's recogniser, and the screen says "Sarvam key not set" |
| `SARVAM_MODEL` | Optional | `saaras:v4` | Sarvam model |
| `SARVAM_MODE` | Optional | `codemix` | Hindi in Devanagari, English words in Latin |
| `GEMINI_API_KEY` | Optional | not set | AI fallback when the built-in parser finds neither who nor how much. Not set: Settings says "key not set" |
| `GEMINI_MODEL` | Optional | `gemini-flash-latest` | Gemini model |
| `BOLPAY_DB` | Set by docker-compose | `/srv/data/bolpay.db` | SQLite file (kept in a Docker volume) |
| `RAIL` | Optional | `sandbox` | Payment rail. Only the built-in test bank exists today |
