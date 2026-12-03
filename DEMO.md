# Ruko in five minutes

Start in mock mode from the project root. Keep Teacher view off for the student walkthrough. Use a desktop viewport if you want to show the optional cursor effect.

```powershell
$env:RUKO_MOCK = "1"
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## 0:00–0:45 · Check the reading

1. Open **Aarav demo** and select **Read photo**.
2. Show the photo beside the editable transcription. Expand **Original photo reading** to show the separate OCR copy.
3. Confirm the reading. Point to the tick on the first line and the red ellipse over the line with the dropped sign.

## 0:45–2:00 · Aarav reaches L1

1. Select **Ask for a hint**. Read the question about substituting `b` into `-b`.
2. Type `x = (5 ± sqrt(1))/2`. Point out the specific praise and the brief reflection prompt.
3. Type `I forgot the minus before b.`
4. Read the habit about brackets. Enter `5, 7` for the twin and open the Mistake Notebook. Show **Download notebook**.

## 2:00–3:45 · Meena reaches L3

1. Select **Reset**, then **Meena demo**, **Read photo**, and **Confirm**. This uses the same photo and transcription as Aarav.
2. Select **Ask for a hint**, then type `I don't know`. The next hint asks for a substitution check.
3. In the two-field form, enter `-2` and `0`, then select **Check substitution**. The tutor now asks for the coefficient `b`.
4. Change **Language** to **Hinglish**. Enter `b = -5`, then `x = (5 ± 1)/2`. Point out that changing the language kept the hint level and progress.
5. Enter `Minus sign chhoot gaya.`, then `5 aur 7` for the twin.

## 3:45–4:35 · Inspect the evidence

1. Turn on **Teacher view**. Show the SymPy verdicts, misconception tag, hint level, and confusion score. Explain that the score chooses help based on the replies.
2. In the editor, change the last line to `x = ?` and confirm. Show the original OCR and the request to check the line. The edit clears the earlier tutoring session and photo mark.

## 4:35–5:00 · Close

Show the **MOCK** badge and the **Effects** toggle. Explain that Gemini reads photos in live mode. SymPy checks student math, and the tutor challenges the student to complete the calculation. For the scripted offline output, run `python scripts/print_journey.py`.
