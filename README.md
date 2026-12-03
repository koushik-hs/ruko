# Ruko

Ruko's deterministic checker reviews handwritten steps for one-variable linear and quadratic equations over the real numbers. It uses SymPy to compute exact solution sets and keeps the original equation's roots out of the serialized diagnosis.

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

## Trying a handwriting photo

From the project root in PowerShell, use the configured Gemini key and model to inspect a photo.

```powershell
$env:RUKO_MOCK = "0"
.\.venv\Scripts\python.exe scripts\try_vision.py .\demo_data\sign_of_b_dropped.jpg --no-cache --expect sign_of_b_dropped
.\.venv\Scripts\python.exe scripts\try_vision.py .\demo_data\wrong_discriminant.jpg --no-cache --expect wrong_discriminant
.\.venv\Scripts\python.exe scripts\try_vision.py .\demo_data\sample_handwriting.jpg --rotate 270 --no-cache --expect forgot_plus_minus
```

The CLI prints the original reading, normalized text, confidence, boxes, checker verdicts, first confirmed wrong step, and inferred misconception as JSON. `--expect` compares the inferred tag with the expected one and exits with status 2 on a mismatch. The sideways sample requires 270 degrees of clockwise rotation after EXIF correction.

Each run saves a new PNG under `.cache/vision/` and reports its full path as `annotated_image`. Compare the PNG with the original and check the printed raw text, especially the student's signs and fraction bars. The overlay uses the same prepared image Gemini sees. A box with valid geometry can still point to the wrong handwriting, so verify its placement visually.

Live responses are cached by prepared image hash, prompt, schema, model, temperature, and normalization version. `--no-cache` makes a fresh request. Use `RUKO_MOCK=1` without `--expect` to exercise the shared fixture offline.

Boxes use `[ymin, xmin, ymax, xmax]` relative to the upright image. A coordinate of 500 is halfway across its axis. A missing, reversed, zero-area, malformed or out-of-range box becomes `null` for that line. Its text remains available for review.

The CLI sets `review_transcription` when Gemini reports confidence below 0.8 or the checker marks a line unverified. Confidence is a review signal. Even a high-confidence reading can contain an OCR error, and a schema-valid response can omit a handwritten line.

To opt into one fresh Gemini request, run the live test explicitly.

```powershell
$env:RUKO_LIVE_TEST = "1"
.\.venv\Scripts\python.exe -m pytest -q -m live
Remove-Item Env:RUKO_LIVE_TEST
```
