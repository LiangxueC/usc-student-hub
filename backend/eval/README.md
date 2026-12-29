# Syllabus extraction accuracy

Measures how much of a syllabus the app extracts correctly, field by field.

From `backend/`, with `GEMINI_API_KEY` in `.env`:

```bash
python -m eval.run            # every sample once
python -m eval.run --runs 3   # repeat, because Gemini's answers vary
```

Each PDF goes through the real `/upload-syllabus/` route, so the same command
compares two branches, and `SYLLABUS_MODEL=... python -m eval.run` compares two Gemini models. It lists every mistake, then a total per field:

- **Right**: found in the syllabus and extracted correctly.
- **Made up**: extracted, but not in the syllabus.
- `assignments` counts titles found; `due_dates` and `categories` also need the title to be found.

## Samples

`samples/` holds fifteen made-up syllabi, each aimed at one difficulty: `schedule_table`
(grid with empty cells), `week_numbers` ("Week 5, Wednesday"), `several_sections`
(lecture, lab and discussion), `prose_only`, `points_based`, `readings` (dates that
aren't assignments), `long_document` (over 50,000 characters) and `scanned` (no text layer).
Three have calendar-style schedules: `day_grid`, `two_day_grid` and `month_calendar`.
In `undecided_dates`, `tba_table` and `rolling_dates`, some graded work has no date yet.
Two are held out, meaning the prompt was written without tuning on them: `split_table` and
`rolling_dates`. If those score much worse than the rest, the prompt fits the samples, not syllabi.
Edit `make_samples.py` to change them.

Made-up samples show which cases break. Only real syllabi show how the app does for students.
Put those in `real/`, which git ignores: `name.pdf` plus an answer key `name.json` in the same
format as the ones in `samples/`. Check the key by hand, because the score is only as good as it is.
