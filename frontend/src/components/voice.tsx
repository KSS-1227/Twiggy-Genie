import { useEffect, useRef, useState } from "react";
import { Mic, Square, Volume2 } from "lucide-react";
type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start(): void;
  stop(): void;
  abort(): void;
  onend: () => void;
  onerror: (e: { error: string }) => void;
  onresult: (e: {
    results: ArrayLike<ArrayLike<{ transcript: string }>>;
  }) => void;
};
function browserRecognition() {
  const w = window as Window & {
    SpeechRecognition?: new () => Recognition;
    webkitSpeechRecognition?: new () => Recognition;
  };
  return w.SpeechRecognition || w.webkitSpeechRecognition;
}
export function VoiceInput({
  transcript,
  disabled,
}: {
  transcript: (text: string) => void;
  disabled: boolean;
}) {
  const active = useRef<Recognition | null>(null);
  const [recording, R] = useState(false),
    [language, L] = useState("en-IN"),
    [status, S] = useState("");
  useEffect(() => () => active.current?.abort(), []);
  function toggle() {
    if (active.current) {
      active.current.stop();
      return;
    }
    const Speech = browserRecognition();
    if (!Speech) {
      S("Speech recognition is unavailable. Type your message instead.");
      return;
    }
    const r = new Speech();
    r.lang = language;
    r.continuous = false;
    r.interimResults = false;
    r.onend = () => {
      if (active.current === r) {
        active.current = null;
        R(false);
      }
    };
    r.onerror = (e) => {
      S(
        e.error === "not-allowed"
          ? "Microphone permission denied. You can still type."
          : "Speech was unavailable. Try again or type.",
      );
      r.onend();
    };
    r.onresult = (e) => {
      transcript(Array.from(e.results, (row) => row[0].transcript).join(" "));
      S("Edit the transcript, then send it when ready.");
    };
    try {
      active.current = r;
      R(true);
      S("Listening…");
      r.start();
    } catch {
      r.onend();
      S("Could not start the microphone. You can still type.");
    }
  }
  return (
    <div>
      <select
        aria-label="Recognition language"
        value={language}
        disabled={recording}
        onChange={(e) => L(e.target.value)}
      >
        <option value="en-IN">English / Hinglish</option>
        <option value="hi-IN">Hindi</option>
      </select>
      <button
        type="button"
        disabled={disabled && !recording}
        aria-label={recording ? "Stop recording" : "Start microphone"}
        aria-pressed={recording}
        onClick={toggle}
      >
        {recording ? <Square size={18} /> : <Mic size={18} />}
      </button>
      {status && <small role="status">{status}</small>}
    </div>
  );
}
export function Speak({
  message,
  language,
  automatic,
}: {
  message: string;
  language: string;
  automatic: boolean;
}) {
  const [status, S] = useState("");
  const playback = useRef<SpeechSynthesisUtterance | null>(null);
  useEffect(() => {
    if (!automatic || !("speechSynthesis" in window)) return;
    const speech = new SpeechSynthesisUtterance(message);
    speech.lang = language;
    playback.current = speech;
    window.speechSynthesis.speak(speech);
    return () => {
      window.speechSynthesis.cancel();
      playback.current = null;
    };
  }, [automatic, language, message]);
  function speak() {
    if (!("speechSynthesis" in window)) {
      S("Speech playback is unavailable.");
      return;
    }
    window.speechSynthesis.cancel();
    const speech = new SpeechSynthesisUtterance(message);
    speech.lang = language;
    speech.onerror = (e) => {
      if (e.error !== "canceled" && e.error !== "interrupted")
        S("Could not play this response.");
    };
    playback.current = speech;
    window.speechSynthesis.speak(speech);
  }
  return (
    <div>
      <button type="button" aria-label="Read aloud" onClick={speak}>
        <Volume2 size={17} />
      </button>
      <button
        type="button"
        onClick={() => {
          if ("speechSynthesis" in window) window.speechSynthesis.cancel();
        }}
      >
        Stop speech
      </button>
      {status && <small role="status">{status}</small>}
    </div>
  );
}

