# Decks, tasks and calendar files

Run `.\scripts\setup.ps1` with the existing launcher stopped, then restart with `.\scripts\start.ps1`. Setup installs the locked local export libraries and upgrades the database. The productivity tools work offline without additional accounts or keys.

## Prepare a deck

1. In **Study Tools**, select a lecture, one or more documents, or both, and generate study material. Open **Flashcard decks and review** and create a named deck. Add comma-separated topic tags if desired.
2. Select saved material that contains generated flashcards. Check the questions to add. You can also search for a passage and write your own question and answer against that source. This works offline even when no generative model is installed.
3. Use **Deck preview** to check the answer, explanation and source location. Edit or delete individual cards here. Opening a source returns to the transcript revision and timestamp or the document revision and page. Removed sources retain their saved attribution.
4. In scheduled review, optionally filter by source or topic, reveal the current answer, then choose **Known** or **Needs review**. MeetIntel records each result in SQLite. A needs-review card returns after ten minutes. Consecutive known results extend the interval up to thirty days. The deck preview includes review history.

### Import into desktop Anki

Download **Export APKG**. In free desktop Anki, choose **File → Import**, select the downloaded package and review the import report. The Browser shows the named deck, questions, answers, explanations, sources and tags. Re-exporting an edited card from the same MeetIntel deck preserves its note identity. Enable updating existing notes in Anki's import options to apply edits. MeetIntel keeps its review schedule locally. Anki manages scheduling inside the imported collection. Removing a card in MeetIntel does not delete a previously imported card in Anki. [Anki package import guide](https://docs.ankiweb.net/importing/packaged-decks.html)

CSV and TSV exports use UTF-8, a header row and separate question, answer, explanation, source and tag columns. Select the matching separator, skip the header and map fields when importing into another application. Formula-like text is escaped for spreadsheet imports. The packaged deck is the preferred format for stable identity across edits.

For a repeatable compatibility check, the official Anki collection engine can run in an isolated environment without changing a desktop profile:

```powershell
.\.venv\Scripts\python.exe -m venv .local\anki-check
.\.local\anki-check\Scripts\python.exe -m pip install "anki==25.9.2"
.\.venv\Scripts\python.exe scripts\verify_anki.py --anki-python .\.local\anki-check\Scripts\python.exe
```

## Review tasks and deadlines

In **Tasks**, choose **Find grounded suggestions** to inspect cited meeting actions, follow-ups and explicit lecture deadlines. Open a citation to check the wording. Unassigned work can have a blank owner. You can create a task manually and set a priority yourself. Repeating the scan skips statements previously imported from the same revision, including rejected suggestions.

Use **Edit task** to review the original date expression, enter the local date and optional time, select the timezone and confirm the date. A saved live recording can anchor a relative date. An imported file's upload time is insufficient evidence for the recording date. Ambiguous numeric dates remain for review. Accepting a suggestion and confirming its date are independent actions.

Use the list and calendar views to filter by source, dates and status. Complete a task when finished or reopen it later. CSV and JSON export reviewed, accepted tasks. Source information is optional. Review the task title and description before sharing an exported file because both can contain source wording.

## Import a calendar file

Select one or more accepted tasks, or choose all confirmed upcoming events, then **Export ICS**. A date-only deadline becomes an all-day event. An explicit time is converted from the saved IANA timezone to UTC. A duration is optional. For a local clock time repeated or skipped by a daylight-saving transition, select an unambiguous time or enter the intended instant in UTC. Re-exporting a task keeps its event UID.

- **Google Calendar** on the web. Open Settings → Import & export, choose the ICS file and destination calendar, then select Import. [Google Calendar import instructions](https://support.google.com/calendar/answer/37118)
- **Outlook on the web or Outlook.com**. Open Calendar → Add calendar → Upload from file, choose the file and destination calendar, then import. [Microsoft calendar import instructions](https://support.microsoft.com/en-us/office/import-or-subscribe-to-a-calendar-in-outlook-com-or-outlook-on-the-web-cff1429c-5af6-41ec-a5b4-74f2c278e98c)
- **Other iCalendar clients**. Use the application's calendar-file import action and select the downloaded ICS file.

Import creates a snapshot in the destination calendar. Subsequent edits in either application stay there. Review the destination application's duplicate-handling behavior before importing a second copy.

## Settings and usage

Settings saves non-secret workspace preferences in SQLite, including operating mode, transcription defaults, language, timezone and request budgets. Saved values for those fields take precedence over environment defaults at startup. Gemini model identifiers and free-tier eligibility come from backend configuration. Per-type cloud permissions and source-specific consent still apply. The launcher accepts keys through its hidden prompt.

Dashboard reads local counts and current work. Analytics groups usage by provider, service and model. Audio reserved for quota control can exceed audio whose transmission was confirmed. Older records may lack sent duration, tokens or latency. Ollama call telemetry starts with this migration. These measurements describe this installation. Google's own console is authoritative for project quotas and billing. Connection testing is explicit and a Google test consumes request quota.
