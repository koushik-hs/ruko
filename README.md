# Ruko

Ruko (“रुको”, “wait, look here”) is an AI maths tutor for Class 10 that finds the line where a student's thinking broke and guides them to fix it without giving away the answer.

## Demo video

VIDEO_LINK_HERE

The video shows two students starting from the same photo, one who gets it quickly and one who stays confused.

## What it does

1. Upload a photo of a maths problem and the student's handwritten working.
2. Gemini reads the handwriting. The student checks and can edit the reading before confirming it.
3. SymPy checks each line against the original equation and flags the first confirmed mistake.
4. Hints from L0 to L4 help the student fix that step.
5. The tutor asks “Why do you think this happened?” Then it explains the likely cause, suggests one habit, and offers a similar practice problem (a twin).
6. The Mistake Notebook keeps the reflection, habit, and practice status. The tutor supports English and Hinglish.

## Quick start

Use Python 3.11. Run these commands from the project root.

**Windows PowerShell**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

**macOS / Linux (Bash or Zsh)**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
```

Reviewers need their own Gemini API key. The committed `.env.example` contains an empty `GEMINI_API_KEY` field and a model name. Create a key for an eligible free-tier project in [Google AI Studio](https://aistudio.google.com/apikey).

Set `GEMINI_API_KEY` in `.env`. The example sets `GEMINI_MODEL` to `gemini-2.5-flash`. Choose a vision-capable model available to your Gemini project if needed. Git ignores `.env` and `.cache/`.

```bash
streamlit run app.py
```

Choose **Formula working**, **Discriminant working**, or **Root branches** to try one of the three practice photos. See the [five-minute demo script](DEMO.md).

## Approach

Gemini reads the handwriting. Python handles the maths and the lesson. For equation and answer lines, SymPy compares real solution sets and expands `±` into both branches. The checker also verifies supported coefficient and discriminant calculations. It labels each step `ok`, `wrong`, or `unverified`.

The detector generates the results each known mistake would produce and checks them against the student's step. If there is no unique match, it returns `unknown` and the tutor gives generic guidance. Tutor messages use hand-written templates.

```text
Photo -> app.py -> vision.py -> llm.py -> Gemini
Editable reading -> app.py -> student confirms
                                 |
                                 v
                             checker.py -> misconceptions.py
                                 |            uses misconceptions.json
                                 v
                             tutor.py -> leak_guard.py -> app.py
```

## How the tutoring works

Each hint level changes the task.

- **L0** Point to the line that needs another look.
- **L1** Ask a guiding question about the step.
- **L2** Ask the student to self-check, for example by substituting a value.
- **L3** Give a smaller calculation to try.
- **L4** Show the corrected setup unevaluated when available. This is a deliberate near-answer. The student still does the calculation. If the tutor cannot offer a supported setup, it asks the student to write the intended operation.

The confusion score starts at 0 and stays between 0 and 8. It uses the student's replies as a simple heuristic. It cannot measure understanding.

- **+1** for asking for a hint or making a new recognised mathematical error.
- **+2** for saying “I don't know” or repeating the same error.
- **+1** for each group of three consecutive unrecognised replies.
- **−2** for a verified sign check, substitution, sub-problem, correction, or twin solution. A recognised but incorrect twin answer adds 1.

L0 is the starting point. Scores **0–1** target L1, **2–3** target L2, **4–5** target L3, and **6–8** target L4. A reply can advance the ladder by one level at most. Praise follows only verified work.

The answer-leak guard replaces messages that directly disclose roots in common forms, such as `x = 2` or a pair of numeric roots. It checks the current problem and switches to the twin during practice. It explicitly allows the tutor's exact unevaluated L4 line. Indirect hints and unusual phrasing can get through.

The app asks the student to confirm the reading before showing a diagnosis. It rejects photos it reads as non-maths and readings with confidence below 0.60, an unsupported problem equation, or no parseable step. If a line still needs checking, the tutor asks the student to review the transcription.

## Supported scope

Class 10 linear and quadratic equations in one variable over the real numbers. [misconceptions.json](ruko/misconceptions.json) contains four quadratic detectors and a fallback.

- `sign_of_b_dropped` — drops the minus in `−b`.
- `wrong_discriminant` — uses a recognised error in the discriminant.
- `forgot_plus_minus` — gives only one branch of `±`.
- `divide_only_part_of_numerator` — divides only part of the numerator.
- `unknown` — the evidence does not fit a single supported pattern.

## Tests

Run from the project root with the virtual environment active.

```bash
python -m pytest -q
```

**163 passed, 0 failed, 1 skipped** on Python 3.11.9 for Windows. The suite runs offline. Tests use `RUKO_MOCK=1` as a test-only switch for matching photo fixtures, or replace Gemini transport with test responses. The skipped test is the opt-in live Gemini test, enabled with `RUKO_LIVE_TEST=1` and a configured key and model.

## Known limitations

- OCR has been checked on only a handful of photos. Handwriting and image quality matter, and readings can vary across requests. The student confirms the reading for that reason.
- The checker can miss a faulty operation that happens to preserve the solution set. The detector covers four mistake patterns.
- The confusion score is a heuristic based on observed replies. The answer-leak guard can miss indirect hints, and students can use repeated self-checks to guess roots.
- Browser checks used headless Chrome. Physical phones, other browsers, and a full accessibility audit remain unverified.

## How I built this

I built Ruko with AI coding help from Codex and used Gemini for vision.

### Decisions I made

- What Gemini reads and what the code checks.
- How the hint ladder changes the task.
- Which misconceptions to cover and how to word the guidance.
- Which replies change the confusion score.
- Which answer disclosures the leak guard blocks.
- Why L4 shows an unevaluated setup.

## Credits

- Streamlit and google-genai — Apache-2.0
- SymPy, httpx, and python-dotenv — BSD-3-Clause
- pydantic and pytest — MIT
- Pillow — MIT-CMU

## Project structure

```text
.
|-- app.py                  Streamlit entry point
|-- ruko/
|   |-- ui/                 Theme and display components
|   |-- vision.py           Photo preparation and transcription
|   |-- llm.py              Gemini client and response cache
|   |-- checker.py          SymPy step checks
|   |-- misconceptions.py   Detector and twin generator
|   |-- misconceptions.json
|   |-- tutor.py            Lesson state and templates
|   `-- leak_guard.py
|-- demo_data/              Three practice photos and their fixtures
|-- scripts/                Journey and vision utilities
|-- tests/                  pytest and Streamlit AppTest
|-- .streamlit/config.toml
|-- .env.example
|-- requirements.txt
`-- DEMO.md
```
