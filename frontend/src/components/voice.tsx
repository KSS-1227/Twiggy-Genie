import { useEffect, useRef, useState } from "react";
import { Mic, Square, Volume2, VolumeX, Languages } from "lucide-react";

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
  const [recording, R] = useState(false);
  const [language, L] = useState("en-IN");
  const [status, S] = useState("");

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
    <div className="flex flex-wrap items-center gap-1.5">
      <div className="relative flex items-center">
        <Languages
          size={14}
          aria-hidden="true"
          className="pointer-events-none absolute left-2.5 text-[#7a6f67]"
        />
        <select
          aria-label="Recognition language"
          value={language}
          disabled={recording}
          onChange={(e) => L(e.target.value)}
          className="!w-auto min-h-[38px] rounded-xl border border-[#e7ddd0] bg-[#faf6f0] !py-1.5 !pl-7 !pr-2.5 text-xs font-semibold text-[#4a423d]"
        >
          <option value="en-IN">EN / Hinglish</option>
          <option value="hi-IN">Hindi</option>
        </select>
      </div>
      <button
        type="button"
        disabled={disabled && !recording}
        aria-label={recording ? "Stop recording" : "Start microphone"}
        aria-pressed={recording}
        onClick={toggle}
        className={
          recording
            ? "min-h-[38px] rounded-xl border border-[#f2cab6] bg-[#fdf0e8] px-3 text-[#c94210] ring-2 ring-[#c94210]/30"
            : "min-h-[38px] rounded-xl border border-[#e7ddd0] bg-[#faf6f0] px-2.5 text-[#4a423d] hover:bg-[#f2e8da]"
        }
      >
        {recording ? (
          <>
            <Square size={15} className="fill-current" />
            <span className="text-xs font-semibold">Stop</span>
          </>
        ) : (
          <Mic size={17} />
        )}
      </button>
      {status && (
        <small
          role="status"
          className="basis-full px-1 text-xs font-medium text-[#8a3b18]"
        >
          {status}
        </small>
      )}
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
    <div className="mt-2 flex flex-wrap items-center gap-1.5">
      <button
        type="button"
        aria-label="Read aloud"
        onClick={speak}
        className="min-h-[32px] rounded-lg border border-[#e7ddd0] bg-[#faf6f0] px-2.5 py-1 text-xs font-semibold text-[#5b514a] hover:bg-[#f2e8da]"
      >
        <Volume2 size={14} />
        <span>Listen</span>
      </button>
      <button
        type="button"
        onClick={() => {
          if ("speechSynthesis" in window) window.speechSynthesis.cancel();
        }}
        className="min-h-[32px] rounded-lg border border-transparent px-2 py-1 text-xs font-medium text-[#756a62] hover:bg-[#f5efe6]"
      >
        <VolumeX size={14} />
        <span>Stop speech</span>
      </button>
      {status && (
        <small role="status" className="text-xs text-[#8a3b18]">
          {status}
        </small>
      )}
    </div>
  );
}
