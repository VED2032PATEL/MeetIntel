# Live recording on Windows

## Record and save

From the repository root, install the multilingual tiny model once and start the workspace. Close an older launcher with Ctrl+C before starting the updated backend.

```powershell
.\.venv\Scripts\python.exe scripts/download_model.py tiny
.\scripts\start.ps1
```

Open **Live Recording**, select the microphone, press **Start recording** and allow microphone access. Edge or Chrome on localhost supports the tested capture path. Device names become available after permission. Speak, pause, resume, stop, and listen to the local preview. Choose **Save audio only**, **Local · base** or **Local · small**. Cache the selected final model first using the same download command. Closing the tab during recording can lose the last unwritten container fragment. Return to the same browser profile and origin to recover earlier fragments under **Saved browser drafts**. Clearing site storage removes those drafts. Saving imports validated media into the regular recording library.

The audio meter and timer follow the microphone. Local captions use a CPU INT8 model retained across overlapping windows. The live page reports measured latency from a browser frame capture time to receipt of a caption when a corresponding time is available. Local text may arrive several seconds after speech. During backlog or inference failure, continue recording and use final transcription after saving. Browser device loss stops capture and offers the available audio. A finalized **live caption** is ephemeral. Subtitle downloads use persisted post-recording transcript revisions.

## Optional Gemini Live

Use an eligible free-tier project, review Google's data handling and confirm permission from participants. In the private backend configuration, select online or automatic AI mode, set `LIVE_TRANSCRIPTION_PROVIDER=gemini` or `auto`, enable `ALLOW_CLOUD_PROCESSING` and `ALLOW_CLOUD_LIVE_AUDIO`, confirm `GEMINI_FREE_TIER_CONFIRMED`, and set positive budgets for requests/minute, requests/day and live minutes/day. Set `GEMINI_LIVE_SESSION_MINUTES` between 1 and 10. Restart with `.\scripts\start.ps1 -PromptForGeminiKey`. Enter the key at the masked prompt. In Settings grant **Live microphone audio**, then confirm both checkboxes in Live Recording. A recorded-audio upload grant is independent. The backend rechecks the live grant before each audio send. On the free tier, Google may use data for product improvement. Keep sensitive conversations local. [Live API](https://ai.google.dev/gemini-api/docs/live-api/live-transcribe) · [Pricing](https://ai.google.dev/gemini-api/docs/pricing)

If Google becomes unavailable, Automatic mode can start local captions on new frames. It never replays audio of uncertain delivery. Interrupted captions can have a gap. A final local batch pass covers the complete saved audio. A browser socket interruption leaves captioning stopped for that capture. Only transient provider setup failures are retried, up to twice within the configured retry budget.

## Speaker diarization

Gemini batch speaker labels are available immediately in the editor. A recording with complete cloud speaker annotations can reuse them without installing Pyannote. For local speaker analysis, accept the Community-1 access terms on Hugging Face and create a free read token. Install in a separate Python 3.11 environment. [Community-1 model and access terms](https://huggingface.co/pyannote/speaker-diarization-community-1) · [Pyannote Audio](https://github.com/pyannote/pyannote-audio)

```powershell
.\.venv\Scripts\python.exe -m venv .venv-diarization
.\.venv-diarization\Scripts\python.exe -m pip install "pyannote.audio==4.0.4"
.\.venv-diarization\Scripts\hf.exe auth login
.\.venv-diarization\Scripts\hf.exe download pyannote/speaker-diarization-community-1 --local-dir data/models/speaker-diarization-community-1
.\.venv-diarization\Scripts\hf.exe auth logout
```

Use the hidden Hugging Face login prompt and decline Git credential storage. If using a custom DATA_DIR, download the model to its models subdirectory. Set `ENABLE_DIARIZATION=true` in the private backend environment and restart. Open a completed transcript, expand **Speaker activity** and choose **Assign speakers**. Leave the count blank for estimation. The queue runs the isolated CPU pipeline under the shared heavy-workload lock with telemetry disabled and offline model loading. The model receives normalized 16 kHz waveform data. Pyannote's optional compressed-media decoding may require system FFmpeg libraries, depending on the installed TorchCodec build.

Activity statistics union each speaker's detected intervals. Simultaneous speakers each accrue time, so totals can exceed recording duration. For Gemini the activity intervals cover annotated words. Low coverage or near-tied speaker overlaps leave an uncertain assignment. Activity names identify tracks. A manual rename creates a new revision and preserves the original labels. Editing text removes outdated word timings for that segment.

## Verification

- **Physical microphone**. Record a spoken phrase. Confirm that the meter moves, pause freezes the timer, resume records the next phrase, and stopping releases the browser microphone indicator. Listen to the preview and the saved recording. Repeat with permission denied and by unplugging an external microphone.
- **Local live ASR**. With the app running, execute the commands below. The fixture is the checksum-verified public JFK clip. This workflow does not access the microphone.

```powershell
.\.venv\Scripts\python.exe scripts/smoke_speech.py --prepare-only
.\.venv\Scripts\python.exe scripts/smoke_live.py --provider local
```

- **Opt-in Gemini Live**. After completing the cloud configuration and granting live permission, run `.\.venv\Scripts\python.exe scripts/smoke_live.py --provider cloud --authorize-google-live`. This sends only the pinned public fixture. A key alone does not authorize the smoke test.
- **Browser regression**. With tiny, base and the public fixture cached, set `$env:MEETINTEL_REAL_ASR='1'` and run `.\scripts\test.ps1 -Browser`. Edge uses an emulated microphone with public audio. Separate tests exercise a broken caption connection and draft recovery.
