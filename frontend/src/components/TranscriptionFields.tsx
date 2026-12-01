import type { Options } from "../services/recordings";

export function TranscriptionFields({
  value,
  onChange,
}: {
  value: Options;
  onChange: (v: Options) => void;
}) {
  const field = <K extends keyof Options>(key: K, v: Options[K]) =>
    onChange({ ...value, [key]: v });
  return (
    <>
      <div className="fields">
        <label>
          Recognition provider
          <select
            value={value.provider}
            onChange={(e) =>
              onChange({
                ...value,
                provider: e.target.value as Options["provider"],
                cloud_consent: false,
              })
            }
          >
            <option value="local">Local · Faster Whisper</option>
            <option value="automatic">Automatic</option>
            <option value="cloud">Cloud · Gemini Transcribe</option>
          </select>
        </label>
        <label>
          Language
          <select
            value={value.language}
            onChange={(e) =>
              field("language", e.target.value as Options["language"])
            }
          >
            <option value="auto">Detect automatically</option>
            <option value="en">English</option>
            <option value="hi">Hindi</option>
            <option value="hinglish">Hinglish · best effort</option>
          </select>
        </label>
        {value.provider !== "cloud" && (
          <>
            <label>
              Whisper model
              <select
                value={value.model}
                onChange={(e) =>
                  field("model", e.target.value as Options["model"])
                }
              >
                {["tiny", "base", "small"].map((m) => (
                  <option key={m}>{m}</option>
                ))}
              </select>
            </label>
            <label>
              Device
              <select
                value={value.device}
                onChange={(e) =>
                  field("device", e.target.value as Options["device"])
                }
              >
                <option value="auto">Automatic</option>
                <option value="cpu">CPU</option>
                <option value="cuda">CUDA</option>
              </select>
            </label>
          </>
        )}
      </div>
      {value.provider !== "local" && (
        <div className="consent-box">
          <label>
            <input
              type="checkbox"
              checked={value.cloud_consent}
              required={value.provider === "cloud"}
              onChange={(e) => field("cloud_consent", e.target.checked)}
            />{" "}
            I authorize sending this recording’s audio to Google for
            transcription.
          </label>
          <p>
            MeetIntel uploads normalized audio chunks and requests deletion
            afterward. Deletion cannot reverse Google’s processing. Workspace
            permissions and free-tier limits also apply.
          </p>
        </div>
      )}
    </>
  );
}
