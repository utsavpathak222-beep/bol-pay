# Bol Pay

Pay by UPI by speaking. A voice-first prototype for blind and low-vision people in India, built for the
India Runs on Voice hackathon (theme: Everyday access for all).

You say "Sharma General Store ko 250 rupaye bhejo". Bol Pay finds the payee in your own saved list,
asks which one if two shops share a name, reads back the bank-registered name and the amount in words
and digits, and waits for your yes. You enter the PIN on a keypad that is never spoken or sent anywhere.

**Demo only:** mock payees and simulated payments. No bank is connected and no real money moves.

Live demo: https://bol-pay-321232997426.asia-south1.run.app (Chrome or Edge, allow the microphone).

## Run it

```
docker compose up --build
```

Open http://localhost:8000 in Chrome or Edge, press **Speak**, and allow the microphone.
No keys are needed. Without a mic, open **Type instead**.

## What the one core flow covers

- English, Hindi, Hinglish and Devanagari in one sentence (the on-screen cards follow the language too), including amounts like "dhai sau" (250),
  "sadhe teen sau" (350), "two fifty" and "₹2,500".
- Matches only saved payees and nicknames ("doodhwala", "Sharma ji ki dukaan"). Two shops with the same name:
  it lists them with their area and when you last paid, and you say "the second one" or the area
  ("Saket wala"). A named area beats a misheard number, and if they disagree it asks again.
- A name that only sounds like a payee ("Sunil" when you saved "Anil Kumar"): it asks, never assumes.
- Every payment is read back and needs a yes. An amount over 3 times your usual for that payee needs a second yes.
- New payee: say "scan code". The beep rises as the QR code nears the centre (demo scan, or the real camera
  where the browser supports barcode detection), then it reads out the registered name.
- PIN keypad: the screen reader announces how many digits are entered, never which ones. The PIN never leaves the page.
- "stop", "cancel" or "ruko" cancels at any step and confirms nothing was paid. "repeat" or "dobara bolo" repeats slowly.
- Silence: after about 8 seconds it asks again; after two misses it asks you to press and speak close to the phone.
- Network drop (Demo settings): the payment shows as pending, it says "Do not pay again", blocks a repeat
  payment to the same payee, and announces when it is confirmed.
- "How much did I spend today?" and "What was my last payment?"
- Replies come back in the language you last spoke.

## How it works

| Part | What |
|---|---|
| Speech in and out | The browser's Web Speech API (en-IN or hi-IN recognition, Indian English and Hindi voices) |
| Conversation | A Python state machine (`app/dialogue.py`) behind one endpoint, `POST /api/turn` |
| Understanding | Built-in parser for amounts, intents and names (`app/parser.py`), fuzzy payee matching (`app/matcher.py`) |
| Optional AI | If `GEMINI_API_KEY` is set, Gemini is asked only when the built-in parser finds neither who nor how much. Without a key the app shows "key not set" and works fully |
| Data | `app/data/payees.json` (8 payees, two Sharma General Stores) and 20 past payments, copied per browser session in memory |

If the AI service is slow, costly or down, nothing breaks: the built-in parser handles the core flow, and
any AI failure just leads to "please say it again".

## Tests

```
uv sync
uv run pytest
```

59 tests cover amounts in three scripts, intents, payee matching, and the full conversation: duplicate payees,
sound-alikes, cancel, unusual amounts, scan, network drop, repeat and silence.

## Optional key

Copy `.env.example` to `.env` and set `GEMINI_API_KEY`. Never commit `.env`.
