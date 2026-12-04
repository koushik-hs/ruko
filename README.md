# Ruko

Ruko (“रुको”, “wait, look here”) is an AI maths tutor for Class 10. It checks handwritten linear and quadratic work, gives hints for the first mistake it can verify, and offers specific guidance for four quadratic mistake patterns.

## Demo video

https://drive.google.com/drive/folders/1Gd7C_YfpwSYINDCWa2Yg4RJEY-h-C571?usp=drive_link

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

Choose **Formula working**, **Discriminant working**, or **Root branches** to try one of the three practice photos.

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

## What Ruko can and cannot do

Ruko checks handwritten work for Class 10 linear and quadratic equations in one variable. It compares each supported step with the original equation and flags the first mistake it can verify. If an earlier line is unclear, it asks the student to check the transcription.

For four common quadratic-formula mistakes, Ruko suggests a likely cause. The rules use the equation’s coefficients, so they can work beyond the demo. The root-answer patterns require two distinct real roots and a unique match.

| Mistake | What Ruko looks for | Example |
| --- | --- | --- |
| Sign of `b` dropped | The answers match using `b` where `−b` belongs. | For `x² − 7x + 12 = 0`, the student writes `x = (−7 ± √1)/2`. |
| Wrong discriminant | On a `D = …` line, the student adds `4ac` or omits `a` from `4ac`. In a root formula, Ruko can also spot a wrong nonnegative integer under the square root when the rest of the formula matches. | For `x² − 9x + 20 = 0`, the student writes `D = 81 + 80` instead of `81 − 80`. |
| Forgot `±` | The student gives exactly one of the two correct roots. | For `x² − 7x + 12 = 0`, the student writes only `x = (7 + 1)/2`. |
| Divided only part | The answers match dividing just one numerator term by `2a`. Ruko checks both versions. | For `x² − 7x + 12 = 0`, the student writes `x = 7 ± √1/2`, dividing only the square-root term. |

If none of the four patterns fits, or several fit, the tutor says the cause is unclear and gives general guidance.

Linear checker tests cover equivalent answers (`1/2` and `0.5` for `2y = 1`) and a step that adds a solution (`x = 2` becoming `x² = 4`). An app test also checks that an incorrect answer to `2x = 8` starts tutoring.

## Tests

Run from the project root with the virtual environment active.

```bash
python -m pytest -q
```

**163 passed, 0 failed, 1 skipped** on Python 3.11.9 for Windows. The suite runs offline. Tests use `RUKO_MOCK=1` as a test-only switch for matching photo fixtures, or replace Gemini transport with test responses. The skipped test is the opt-in live Gemini test, enabled with `RUKO_LIVE_TEST=1` and a configured key and model.

## Known limitations

- **Reading handwriting can go wrong.** I tested the reader on only a few photos. Messy handwriting, poor light or a blurry photo can cause misreads, and the same photo can be read slightly differently on different tries. This is why the student checks the reading and can correct it before the app shows a diagnosis.

- **Ruko can miss a mistake that doesn't change the answers.** It finds the broken step by checking whether a line still gives the same answers as the original equation. If a student makes an error but the answers happen to stay the same, Ruko sees nothing wrong with that step.

- **Only four mistakes get a specific explanation.** Ruko checks supported linear and quadratic steps. Specific explanations cover the four quadratic patterns above. Other mistakes get general guidance.

- **The confusion score is a rough guide.** It counts things the student does, such as "I don't know", wrong replies and hint requests. It does not measure what the student actually understands.

- **Hints can leak by accident.** Ruko checks tutor messages for direct disclosures of the final answer. It can still miss an indirect clue. A student could also try many values in the self-check to guess the answer.

- **Not fully tested on every device.** I tested in desktop Chrome in headless mode. I have not tested on other browsers or on a range of real phones, and I have not done a full accessibility check.

## How I built this

I built Ruko with AI coding help from Codex and used Gemini for vision.
Claude helped me review my design decisions.

## Decisions I made

- **Gemini reads the handwriting, and code does the maths.** AI can make maths mistakes, so I don't let it judge right or wrong. SymPy checks every step, so the result is the same every time.
- **The student checks the reading first.** Handwriting reading can be wrong, so the student can fix it before Ruko says anything about their working.
- **Circle the line, don't give the answer.** Ruko circles the first step that went wrong and marks the earlier steps as solid, like a teacher pointing at one line in a notebook.
- **Hints go up level by level.** First "look at this line", then a question, then a self-check, then a smaller problem, and last the corrected step, not worked out. Each level uses a different approach instead of repeating the hint.
- **Praise only when it is earned.** Ruko praises a specific thing the student did, such as checking their answer by substituting it back. Generic "well done" messages feel fake, so I left them out.
- **Explain why, not just what.** After the student fixes the step, Ruko asks them to explain what went wrong in their own words. Then it gives the root cause and one habit to avoid the mistake next time.
- **Mistake Notebook.** At the end, the student gets a page with what happened, why, and their habit, so there is something to look back on.
- **Hints in English and Hinglish.** Students learn faster and feel less nervous when a tutor talks like they do. So every hint, praise note, explanation and the notebook page can be switched to Hinglish. The maths stays in normal notation (x² − 5x + 6 = 0), and only the words change. I wrote these messages by hand instead of machine-translating them, so the tone stays natural and Gemini can never change a hint into something that gives away the answer.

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
`-- requirements.txt
```
