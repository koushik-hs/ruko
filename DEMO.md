# Five minutes with Ruko

Follow the [README quick start](README.md#quick-start) to set up your own Gemini key in `.env`. With the virtual environment active, launch the live app from the project root.

```bash
streamlit run app.py
```

## 0:00–0:50 · Read the handwriting

Select **Formula working**. The button sends a real practice photo through the same pipeline as an upload. Point to the signs in the photograph and compare them with the editable reading. Expand **Original photo reading** to show the preserved copy. Correct any transcription slips against the photo before selecting **Confirm**. An edit removes the photo mark because its location can no longer be trusted.

## 0:50–2:00 · Find the line

For the photographed equation x² − 5x + 6 = 0, the student's formula starts with −5 in the numerator. With the signs transcribed as written, the tutor draws attention to that line. Select **Ask for a hint**, then enter `x = (5 ± √1)/2`. Read the teacher's margin note. At the reflection prompt, type `I dropped the minus before b.`

## 2:00–2:45 · Open the notebook and try the twin

After the reflection, select **See my notebook**. Show the reflection, habit, and **Not attempted yet** status. Select **Back to lesson** and read the twin equation. For x² − 12x + 35 = 0, enter `5, 7`. If the app offers a different twin, solve the equation on screen. The notebook now shows **Solved**. Select **Download notebook** to save a text copy.

## 2:45–4:00 · Try the longer hint path

Select **Back to lesson**, then **Find the line** in the breadcrumb. The lesson returns to its first hint with the later answers and notebook entry cleared. Select **Ask for a hint**, then enter `I don't know`. In the substitution form enter `−2` and `0`, then check the result. At the smaller question, enter `b = −5`. Switch to **Hinglish** and enter `x = (5 ± 1)/2`. Teacher view shows how the replies changed the hint level and confusion score.

## 4:00–5:00 · Check the reading and try another photo

Select **Check reading** using the keyboard. Change just the last line to `x = ?` and confirm. The tutor asks for a transcription check. Select **Upload**, then **Discriminant working** or **Root branches**. Each opens its own photographed work. Re-selecting the same image and orientation can reuse a cached Gemini response.

If setup or quota interrupts the demo, check the key, model and connection, then select **Retry** on the same photo. An unusable reading instead asks for a clearer photo of both the question and the attempt.

Live OCR can vary. Check the signs against the photograph during the demo.
