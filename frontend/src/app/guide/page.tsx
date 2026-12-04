"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { Card, KindChip, SectionHeading } from "@/components/ui";

type Citation = {
  n: number;
  document: string;
  heading: string | null;
  excerpt: string;
  kind?: string;
  source_name?: string;
};

type GuideAnswer = {
  answer: string;
  grounded: boolean;
  refused: boolean;
  reason: string | null;
  citations: Citation[];
  evidence: { excerpt: string; document_slug: string; score: number; kind: string }[];
  caveats: string[];
  conversation_id?: string;
  latency_ms?: number;
};

type Turn = { role: "user" | "assistant"; text: string; meta?: GuideAnswer };

const SUGGESTIONS = [
  "What is the difference between susceptibility and a flood forecast?",
  "How do I prepare my household before the wet season?",
  "Why does the soil data show as unavailable in Port Harcourt?",
  "Will it flood in my area tomorrow?",
];

export default function GuidePage() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns, busy]);

  async function ask(question: string) {
    const q = question.trim();
    if (!q || busy) return;
    setInput("");
    setError(null);
    setTurns((t) => [...t, { role: "user", text: q }]);
    setBusy(true);
    try {
      const r = await api.post<GuideAnswer>("/terraguide/ask", {
        question: q,
        conversation_id: conversationId,
      });
      if (r.conversation_id) setConversationId(r.conversation_id);
      setTurns((t) => [...t, { role: "assistant", text: r.answer, meta: r }]);
    } catch (e) {
      setError((e as { message?: string }).message || "TerraGuide could not answer right now.");
      setTurns((t) => [...t, { role: "assistant", text: "Something went wrong. Try again in a moment." }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
      <SectionHeading
        eyebrow="Grounded assistant"
        title="TerraGuide"
        description="Answers drawn only from TerraPulse's documented methodology and preparedness guidance. If the evidence is weak, it says so instead of guessing."
      />

      <div className="mt-6 space-y-3">
        {turns.length === 0 && (
          <Card className="p-5">
            <p className="text-sm leading-relaxed text-forest/65">
              Ask about how flood risk is estimated, what the numbers mean, how to interpret a
              nowcast, or how to prepare. TerraGuide will not invent rainfall figures, and it does
              not issue warnings — for those, it points you to NiMet, NIHSA and NEMA.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  onClick={() => ask(s)}
                  className="rounded-lg border border-forest/12 bg-white px-3 py-1.5 text-left text-[12px] text-forest/70 transition-colors hover:border-jade/40 hover:text-forest"
                >
                  {s}
                </button>
              ))}
            </div>
          </Card>
        )}

        {turns.map((t, i) =>
          t.role === "user" ? (
            <div key={i} className="flex justify-end">
              <div className="max-w-[85%] rounded-2xl rounded-br-md bg-forest px-4 py-2.5 text-sm leading-relaxed text-offwhite">
                {t.text}
              </div>
            </div>
          ) : (
            <AssistantTurn key={i} turn={t} />
          ),
        )}

        {busy && (
          <div className="flex items-center gap-2 px-1 text-sm text-forest/45">
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-jade [animation-delay:-0.2s]" />
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-jade [animation-delay:-0.1s]" />
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-jade" />
            <span className="ml-1 text-xs">Searching the knowledge base</span>
          </div>
        )}
        {error && <p className="rounded-lg bg-coral/8 px-3 py-2 text-xs text-coral-600">{error}</p>}
        <div ref={endRef} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(input);
        }}
        className="sticky bottom-4 mt-5"
      >
        <div className="flex gap-2 rounded-2xl bg-white p-2 shadow-lift ring-1 ring-forest/8">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask TerraGuide a question…"
            aria-label="Your question"
            className="flex-1 bg-transparent px-3 py-2 text-sm outline-none placeholder:text-forest/35"
          />
          <button
            type="submit"
            disabled={busy || !input.trim()}
            className="rounded-xl bg-forest px-4 py-2 text-sm font-semibold text-offwhite transition-colors hover:bg-forest-700 disabled:opacity-40"
          >
            Ask
          </button>
        </div>
      </form>

      <p className="mt-3 text-[11px] leading-relaxed text-forest/40">
        TerraGuide is a document-grounded assistant. It retrieves passages from a curated
        knowledge base and cites them. It cannot see live conditions unless you ask it to, and it is
        not a substitute for official warnings.
      </p>
    </div>
  );
}

function AssistantTurn({ turn }: { turn: Turn }) {
  const [showEvidence, setShowEvidence] = useState(false);
  const meta = turn.meta;

  return (
    <div className="flex gap-2.5">
      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-jade/15 text-xs font-bold text-jade-600">
        TP
      </div>
      <div className="min-w-0 flex-1">
        <div className="rounded-2xl rounded-tl-md bg-white px-4 py-3 shadow-sm ring-1 ring-forest/6">
          {meta?.refused && (
            <div className="mb-2 flex items-center gap-2">
              <span className="rounded-md bg-amber/18 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-600">
                Declined to guess
              </span>
              {meta.reason && (
                <span className="text-[10px] text-forest/40">{meta.reason.replace(/_/g, " ")}</span>
              )}
            </div>
          )}
          <div className="whitespace-pre-wrap text-sm leading-relaxed text-charcoal/85">{turn.text}</div>

          {meta?.caveats && meta.caveats.length > 0 && (
            <div className="mt-2.5 space-y-1 rounded-lg bg-amber/10 px-3 py-2">
              {meta.caveats.map((c, i) => (
                <p key={i} className="text-[11px] leading-relaxed text-amber-600">
                  ⚑ {c}
                </p>
              ))}
            </div>
          )}
        </div>

        {meta?.citations && meta.citations.length > 0 && (
          <div className="mt-2">
            <button
              onClick={() => setShowEvidence((v) => !v)}
              className="flex items-center gap-1.5 text-[11px] font-semibold text-jade-600 hover:underline"
              aria-expanded={showEvidence}
            >
              <span
                className="inline-block transition-transform"
                style={{ transform: showEvidence ? "rotate(90deg)" : "none" }}
              >
                ▸
              </span>
              {meta.citations.length} source{meta.citations.length > 1 ? "s" : ""}
            </button>
            {showEvidence && (
              <ol className="mt-2 space-y-2">
                {meta.citations.map((c) => (
                  <li key={c.n} className="rounded-xl bg-white/60 px-3 py-2 ring-1 ring-forest/6">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-[10px] text-forest/35">[{c.n}]</span>
                      <span className="text-[11px] font-semibold text-forest/75">{c.document}</span>
                      {c.kind && <KindChip kind={c.kind === "knowledge" ? "observed" : c.kind} />}
                    </div>
                    {c.heading && <p className="mt-0.5 text-[10px] text-forest/45">{c.heading}</p>}
                    <p className="mt-1 text-[11px] leading-relaxed text-forest/55">“{c.excerpt}”</p>
                    {c.source_name && (
                      <p className="mt-1 text-[10px] text-forest/35">{c.source_name}</p>
                    )}
                  </li>
                ))}
              </ol>
            )}
          </div>
        )}
        {meta?.latency_ms != null && (
          <p className="mt-1 text-[10px] text-forest/30">{Math.round(meta.latency_ms)} ms</p>
        )}
      </div>
    </div>
  );
}
