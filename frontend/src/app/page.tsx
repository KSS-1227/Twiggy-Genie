import { Soup } from "lucide-react";
import { Status } from "../components/status";

export default function Home() {
  return (
    <div className="mx-auto flex min-h-svh max-w-6xl flex-col px-6 md:px-12">
      <header className="flex items-center gap-3 border-b border-border py-6 text-xl font-bold tracking-tight">
        <span className="rounded-xl bg-primary p-2 text-white"><Soup aria-hidden /></span>
        Twiggy Genie
      </header>
      <main className="grid flex-1 content-center items-center gap-6 py-10 md:grid-cols-[1.15fr_1fr] md:gap-12">
        <section>
          <p className="mb-5 text-xs font-bold uppercase tracking-[.18em] text-primary">In development</p>
          <h1 className="text-5xl leading-[1.02] font-bold tracking-[-.06em] sm:text-6xl lg:text-7xl">
            Food ordering,<br/><em className="font-serif font-normal text-primary">in your words.</em>
          </h1>
          <p className="mt-6 mb-8 max-w-md text-lg leading-relaxed text-stone-700">
            Soon you’ll be able to tell Genie what you’re craving, explore local menus and order a meal that fits your preferences and budget.
          </p>
          <Status />
        </section>
        <svg aria-hidden="true" viewBox="0 0 420 360" className="mx-auto w-full max-w-64 md:max-w-full">
          <ellipse cx="210" cy="310" rx="156" ry="15" fill="#eed7b6"/>
          <g stroke="#372117" strokeWidth="5" strokeLinejoin="round" strokeLinecap="round">
            <path fill="#fff" d="M47 179Q60 302 210 302T373 179Z"/>
            <path fill="#ff732e" d="M47 179H373Q372 201 365 215H55Z"/>
            <ellipse cx="210" cy="179" rx="163" ry="34" fill="#fff4da"/>
            <path fill="#ffb747" d="M70 185Q85 140 128 150Q159 100 209 148Q259 105 286 153Q334 139 350 185Q210 232 70 185Z"/>
            <path fill="none" d="M105 182q30-40 65 0t65 0t65 0M170 246q7 14 16 0m48 0q7 14 16 0m-51 13q11 11 22 0"/>
            <path fill="#709856" d="M263 168Q274 99 331 105Q322 159 263 168ZM134 161Q84 152 83 105Q129 109 134 161Z"/>
            <path fill="#ff732e" d="M201 20Q204 76 259 78Q204 82 201 133Q196 82 146 78Q196 75 201 20Z"/>
            <path fill="#ffc545" d="M284 36Q286 59 307 60Q286 62 284 85Q281 62 260 60Q281 58 284 36Z"/>
          </g>
        </svg>
      </main>
    </div>
  );
}
