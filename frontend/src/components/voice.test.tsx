/** @vitest-environment jsdom */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { VoiceInput, Speak } from "./voice";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("places recognized speech in an editable transcript without submitting", () => {
  const transcript = vi.fn();
  class Speech {
    onresult!: (event: { results: { transcript: string }[][] }) => void;
    start() {
      this.onresult({
        results: [[{ transcript: "Haan, order confirm karo" }]],
      });
    }
    abort() {}
  }
  vi.stubGlobal("SpeechRecognition", Speech);
  render(<VoiceInput transcript={transcript} disabled={false} />);
  fireEvent.click(screen.getByRole("button", { name: "Start microphone" }));
  expect(transcript).toHaveBeenCalledWith("Haan, order confirm karo");
  expect(screen.getByText(/Edit the transcript/)).toBeTruthy();
});
it("plays only the response and supports stopping", () => {
  const speak = vi.fn(),
    cancel = vi.fn();
  vi.stubGlobal("speechSynthesis", { speak, cancel });
  vi.stubGlobal(
    "SpeechSynthesisUtterance",
    class {
      constructor(public text: string) {}
    },
  );
  render(
    <Speak message="Your order is ready." language="hi-IN" automatic={false} />,
  );
  expect(speak).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Read aloud" }));
  expect(speak).toHaveBeenCalledWith(
    expect.objectContaining({ text: "Your order is ready.", lang: "hi-IN" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Stop speech" }));
  expect(cancel).toHaveBeenCalledTimes(2);
});
