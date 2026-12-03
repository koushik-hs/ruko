# Ruko

Ruko is a bilingual tutor for handwritten one-variable linear and quadratic equations over the real numbers. A student confirms the photo transcription, gets help with the first line that needs attention, and tries a new equation before saving a Mistake Notebook entry.

## Setup

Run these commands from the project root in PowerShell with Python 3.11 or newer installed.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set `GEMINI_API_KEY` and `GEMINI_MODEL` in the project's `.env`. Choose a vision-capable Gemini model available to your account, then start the app.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Gemini reads photos by default. Upload your own, rotate it if needed and select **Read photo**, or choose **Formula working**, **Discriminant working**, or **Root branches** for one of the three real practice photos. Selecting a practice photo starts transcription immediately. The third photo opens upright. If the service is unavailable, the page keeps your photo and offers **Retry** after you check your setup.

## Architecture

```text
Photo → orient and resize → Gemini transcription (cached by image and request)
      → check for readable maths → original reading + editable copy → confirmation
      → SymPy checker → misconception detector → tutoring session
      → verified correction → reflection and habit → twin → notebook
```

`app.py` renders controls and keeps one tutoring session per browser session. `vision.py` prepares the image and preserves the OCR separately from edits. `checker.py` finds mathematical evidence. `misconceptions.py` identifies likely patterns and builds a twin equation. `tutor.py` selects the next message and `leak_guard.py` checks it before display. Tutor replies and scoring run without an LLM.

A reading can enter the lesson when Gemini identifies handwritten maths working, confidence is at least **0.60**, the question parses as a supported equation, and at least one step parses. A parseable line can still contain a mathematical mistake. Rejected photos get an upload prompt. Mixed readable and unreadable steps go to transcription review. The confidence cutoff is a product heuristic and has not been calibrated against a labelled photo collection.

The breadcrumb links back to stages the student reached. **Check reading** clears the diagnosis and chat while keeping the draft. Returning to a tutoring stage builds a fresh diagnosis and replays just the replies needed to reach its beginning. **Upload** starts a new attempt. A transcription edit also invalidates the photo boxes. Display formatting uses symbols such as x², −, ± and √ without changing the underlying OCR or its signs.

## Tutoring policy

The four detectors cover a dropped sign on `b`, an incorrect discriminant, a missing `±` branch, and division applied to only part of a numerator. Ambiguous or unsupported cases use `unknown` and get a clarification prompt.

The confusion score is a heuristic for choosing an amount of help. It ranges from 0 to 8. A hint request or a new mathematical error adds 1, uncertainty or a repeated error adds 2, and three consecutive unrecognized replies add 1. Verified progress subtracts 2. The tutor climbs one level at a time through pointing, asking a question, checking a substitution, trying a smaller problem, and showing the setup.

L4 deliberately gives a near-answer. It can show the corrected unevaluated formula and leave the simplification to the student. The leak guard checks familiar direct root disclosures in English and Hinglish, including a single root or an equivalent numeric form. It allows the exact template-generated L4 line and uses plain fallback guidance if a message is flagged. Unusual wording and indirect mathematical disclosures can evade these focused patterns. During practice, the guarded values are the twin’s roots.

## Checker behavior

- `step_verdicts` records `ok`, `wrong`, or `unverified` in transcription order. For equations and root answers, the verdict compares the full set with the original equation. The checker expands `±` into two branches. Root order and repeated roots do not change a set.
- `local_equivalence` records whether a line agrees with the preceding checked equation or set of values, starting with the original equation. Auxiliary lines have no local comparison. An unreadable line breaks the local comparison, and later steps can still be checked against the original.
- The checker reports the first confirmed wrong line and the first unverified line. It sets `needs_transcription_confirmation` when an unverified line could hide an earlier mistake. A correct final answer can coexist with an earlier wrong or unverified step.
- Quadratic coefficient assignments (`a`, `b`, `c`) and discriminant equalities (`D`) are checked using the original polynomial after moving everything to the left. The checker uses the raw auxiliary line when available so it can check each link of a written equality chain.

## Limitations

- Solution-set comparison checks which values solve the equation. It cannot establish the student's reasoning or catch an incorrect operation that happens to preserve the same set, including a switch between unrelated equations with no real roots.
- The checker can flag a supported equation that introduces or loses a root. It cannot infer the operation that caused the change. Division by an expression containing the unknown and squaring that produces a polynomial above degree two are unverified. Both are outside the supported parser and equation scope.
- Coefficient and discriminant checks use the original equation's coefficients. Correct calculations based on a rescaled equation can receive a `wrong` verdict. Other scratch work, general equality chains, and prose answers such as “no real roots” are outside the supported notation. A bare numeric expression supplied as a calculation or answer is interpreted as a candidate root.
- The parser accepts a bounded subset of mathematical notation. Unreadable handwriting, malformed syntax, unknown symbols, and unsupported functions or expressions can produce an `unverified` verdict. A transcription error that still forms valid math can affect the verdict.

## Tests

With the project requirements installed in Python 3.11 or newer, run `python -m pytest -q` from the project root. The automated tests run without live Gemini requests.

The offline suite recorded **162 passed, 1 skipped**. The skipped test is the opt-in live Gemini request. Streamlit AppTest covers the three demo files and cache reuse, missing credentials and retry, unusable photos, edits and backward navigation, substitution, language changes, twin practice and the notebook. Tests exercise the live code path with a substituted Gemini transport or explicitly select a fixture by its prepared-photo hash with the process environment switch `RUKO_MOCK=1`.

Headless Chrome exercised the fixture journey through notebook download, keyboard back-navigation, disabled future stages, the red ellipse and reduced motion. At a 390px viewport, the photo and editor stacked without horizontal overflow and the measured breadcrumb target was 44px tall. Calculated text contrast on paper is 13.78:1 for ink, 4.68:1 for muted ink and 4.62:1 for red. These checks cover the specified text pairs. Physical devices, other browser engines, live Gemini through the browser and a full accessibility audit remain unverified.

Run `python scripts/print_journey.py` to print the Aarav and Meena simulations in English and Hinglish. See [DEMO.md](DEMO.md) for the five-minute walkthrough.

## Trying a handwriting photo

From the project root in PowerShell, use the configured Gemini key and model to inspect a photo.

```powershell
.\.venv\Scripts\python.exe scripts\try_vision.py .\demo_data\sign_of_b_dropped.jpg --no-cache --expect sign_of_b_dropped
.\.venv\Scripts\python.exe scripts\try_vision.py .\demo_data\wrong_discriminant.jpg --no-cache --expect wrong_discriminant
.\.venv\Scripts\python.exe scripts\try_vision.py .\demo_data\sample_handwriting.jpg --rotate 270 --no-cache --expect forgot_plus_minus
```

The CLI prints the original reading, normalized text, confidence, boxes, checker verdicts, first confirmed wrong step, and inferred misconception as JSON. `--expect` compares the inferred tag with the expected one and exits with status 2 on a mismatch. The sideways sample requires 270 degrees of clockwise rotation after EXIF correction.

For a usable reading, the CLI saves a new PNG under `.cache/vision/` and reports its full path as `annotated_image`. Compare the PNG with the original and check the printed raw text, especially the student's signs and fraction bars. The overlay uses the same prepared image Gemini sees. A box with valid geometry can still point to the wrong handwriting, so verify its placement visually. An unusable reading returns a re-upload message and exits with status 2 before diagnosis.

Live responses are cached by prepared image hash, prompt, schema, model, temperature, and normalization version. `--no-cache` makes a fresh request.

Boxes use `[ymin, xmin, ymax, xmax]` relative to the upright image. A coordinate of 500 is halfway across its axis. A missing, reversed, zero-area, malformed or out-of-range box becomes `null` for that line. Its text remains available for review.

The CLI sets `review_transcription` when Gemini reports confidence below 0.8 or the checker marks a line unverified. Confidence is a review signal. Even a high-confidence reading can contain an OCR error, and a schema-valid response can omit a handwritten line.

To opt into one fresh Gemini request, run the live test explicitly.

```powershell
$env:RUKO_LIVE_TEST = "1"
.\.venv\Scripts\python.exe -m pytest -q -m live
Remove-Item Env:RUKO_LIVE_TEST
```

## Demo and credits

Demo video link pending recording.

Built with Codex and Gemini. The notebook uses Fraunces for headings, Hind for body text and Caveat for teacher notes. Google Fonts supplies the typefaces when available, with local system fallbacks.
