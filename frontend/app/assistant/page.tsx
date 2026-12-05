"use client";

import { Bot, Send } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { AssistantAnswer } from "@/components/assistant/answer";
import { PageHeader } from "@/components/news/section";
import { ErrorState } from "@/components/news/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { aiApi } from "@/services/news";
import type { AskResponse } from "@/types";

const EXAMPLES = [
  "What is happening in the AI industry this week?",
  "What did OpenAI, Anthropic and Google DeepMind release recently?",
  "Which new open-weight models came out this month?",
  "What are the most discussed AI research papers this week?",
  "News about NVIDIA and AI chips",
];

interface Turn {
  question: string;
  response?: AskResponse;
  error?: unknown;
}

function Assistant() {
  const params = useSearchParams();
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const asked = useRef(false);
  const bottom = useRef<HTMLDivElement>(null);

  async function ask(q: string) {
    const text = q.trim();
    if (text.length < 3 || busy) return;
    setQuestion("");
    setBusy(true);
    setTurns((t) => [...t, { question: text }]);
    try {
      const response = await aiApi.ask(text);
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, response } : x)));
    } catch (error) {
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, error } : x)));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    const q = params.get("q");
    if (q && !asked.current) {
      asked.current = true;
      void ask(q);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  useEffect(() => {
    // Block body: scrollIntoView can return a Promise, which React must not receive as a cleanup.
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title="Ask AI Pulse"
        description="Answers are written only from articles in the AI Pulse database, and every claim cites its source. If the news doesn't cover your question, the assistant says so."
      />
      {turns.length === 0 && (
        <div className="mb-6 grid gap-2 sm:grid-cols-2">
          {EXAMPLES.map((e) => (
            <button key={e} type="button" onClick={() => ask(e)} className="rounded-xl border p-3 text-left text-sm transition-colors hover:bg-muted">{e}</button>
          ))}
        </div>
      )}
      <div className="space-y-8">
        {turns.map((t, i) => (
          <div key={i} className="space-y-3">
            <p className="ml-auto w-fit max-w-[85%] rounded-2xl bg-foreground px-4 py-2 text-sm text-background">{t.question}</p>
            <div className="flex gap-3">
              <span className="grid size-8 shrink-0 place-items-center rounded-full bg-muted"><Bot className="size-4" /></span>
              <div className="min-w-0 flex-1">
                {t.response ? <AssistantAnswer res={t.response} onFollowUp={ask} />
                  : t.error ? <ErrorState error={t.error} />
                  : <div className="space-y-2" role="status"><p className="text-xs text-muted-foreground">Reading the sources with the local AI model — this can take up to a minute.</p><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-2/3" /></div>}
              </div>
            </div>
          </div>
        ))}
      </div>
      <div ref={bottom} />
      <form
        className="sticky bottom-4 mt-8 flex items-end gap-2 rounded-2xl border bg-background p-2 shadow-sm"
        onSubmit={(e) => { e.preventDefault(); void ask(question); }}
      >
        <Textarea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void ask(question); } }}
          placeholder="Ask about the news…"
          aria-label="Your question"
          rows={1}
          maxLength={1000}
          className="min-h-10 resize-none border-0 shadow-none focus-visible:ring-0"
        />
        <Button type="submit" size="icon" disabled={busy || question.trim().length < 3} aria-label="Ask"><Send /></Button>
      </form>
    </div>
  );
}

export default function AssistantPage() {
  return <Suspense><Assistant /></Suspense>;
}
