"use client";

import { useCallback, useEffect, useState } from "react";
import { apiClient, ApiError } from "@/lib/api/client";

export interface SourceCitation {
  document_id: string;
  document_title: string;
  chunk_index: number;
  score: number;
  snippet: string;
}

export interface KnowledgeQueryResponse {
  query: string;
  answer: string;
  grounded: boolean;
  citations: SourceCitation[];
  missing_evidence: boolean;
  model: string;
}

export interface KnowledgeHistoryItem extends KnowledgeQueryResponse {
  id: string;
  latency_ms?: number | null;
  created_at: string;
}

const SAMPLE_PROMPTS = [
  {
    label: "Failover Procedure",
    query: "How do you promote the read replica during primary node outage?",
  },
  {
    label: "Health Check Thresholds",
    query: "What are the health check timeout thresholds for the API gateway?",
  },
  {
    label: "Unrelated Test (Insufficient Evidence)",
    query: "What is the orbital trajectory calculation for satellite constellation uplink?",
  },
];

export default function KnowledgeQuery() {
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(5);
  const [similarityThreshold, setSimilarityThreshold] = useState(0.6);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<KnowledgeQueryResponse | null>(null);
  const [history, setHistory] = useState<KnowledgeHistoryItem[]>([]);

  const fetchHistory = useCallback(async () => {
    try {
      const items = await apiClient.get<KnowledgeHistoryItem[]>("/knowledge/history?limit=10");
      if (Array.isArray(items)) {
        setHistory(items);
      }
    } catch {
      // Non-blocking history fetch
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function loadInitialHistory() {
      try {
        const items = await apiClient.get<KnowledgeHistoryItem[]>("/knowledge/history?limit=10");
        if (active && Array.isArray(items)) {
          setHistory(items);
        }
      } catch {
        // Non-blocking history fetch
      }
    }
    loadInitialHistory();
    return () => {
      active = false;
    };
  }, []);

  async function handleQuery(e?: React.FormEvent, customQuery?: string) {
    if (e) e.preventDefault();
    const activeQuery = customQuery !== undefined ? customQuery : query;
    const trimmed = activeQuery.trim();

    if (!trimmed) {
      setError("Please enter a question to query your workspace runbooks.");
      return;
    }

    if (trimmed.length < 3) {
      setError("Operational question must be at least 3 characters long.");
      return;
    }

    if (trimmed.length > 1000) {
      setError("Operational question cannot exceed 1,000 characters.");
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const data = await apiClient.post<KnowledgeQueryResponse>("/knowledge/query", {
        query: trimmed,
        top_k: topK,
        similarity_threshold: similarityThreshold,
      });
      setResult(data);
      fetchHistory();
    } catch (err: unknown) {
      let msg = "Failed to query the knowledge base.";
      if (err instanceof ApiError) {
        if (err.status === 429) {
          msg = err.message || "LLM provider or query rate limit exceeded (429). Please wait a moment before querying again.";
        } else if (err.status === 422) {
          msg = `Validation error (422): ${err.message}`;
        } else if (err.status === 502) {
          msg = err.message || "LLM provider gateway error (502). Please verify your AI provider credentials or quota.";
        } else if (err.status === 503) {
          msg = err.message || "LLM provider service is temporarily unavailable (503).";
        } else {
          msg = err.message;
        }
      } else if (err instanceof Error) {
        msg = err.message;
      }
      setError(msg);
    } finally {
      setLoading(false);
    }
  }

  function handleSelectSample(sampleQuery: string) {
    setQuery(sampleQuery);
    handleQuery(undefined, sampleQuery);
  }

  function handleReset() {
    setQuery("");
    setResult(null);
    setError(null);
  }

  return (
    <div className="space-y-6" id="knowledge-query-section">
      {/* Query Input Card */}
      <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-6 backdrop-blur-xl">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-5 border-b border-zinc-800/80">
          <div>
            <h2 className="text-lg font-bold text-white flex items-center gap-2">
              <svg className="w-5 h-5 text-indigo-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M8.228 9c.549-1.165 2.03-2 3.772-2 2.21 0 4 1.343 4 3 0 1.4-1.278 2.575-3.006 2.907-.542.104-.994.54-.994 1.093m0 3h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
                />
              </svg>
              RAG Knowledge Assistant
            </h2>
            <p className="text-xs text-zinc-400 mt-1">
              Ask operational disaster recovery questions. Answers are synthesized strictly from workspace runbooks with verbatim citations.
            </p>
          </div>
          <span className="self-start sm:self-auto px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
            Evidence-Grounded RAG
          </span>
        </div>

        {/* Sample Prompt Chips */}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
            Suggested Prompts:
          </span>
          {SAMPLE_PROMPTS.map((p, idx) => (
            <button
              key={idx}
              id={`sample-prompt-btn-${idx}`}
              type="button"
              onClick={() => handleSelectSample(p.query)}
              disabled={loading}
              className="px-2.5 py-1 rounded-lg text-xs font-medium bg-zinc-800/80 text-zinc-300 hover:bg-zinc-700 hover:text-white border border-zinc-700/60 transition-colors disabled:opacity-50 text-left"
            >
              {p.label}
            </button>
          ))}
        </div>

        {/* Query Form */}
        <form onSubmit={handleQuery} className="mt-5 space-y-4">
          <div>
            <label htmlFor="knowledge-query-input" className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-1.5">
              Operational Question
            </label>
            <div className="relative">
              <textarea
                id="knowledge-query-input"
                rows={3}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Ask about failover procedures, health checks, rollback plans, or replication topologies..."
                disabled={loading}
                required
                minLength={3}
                maxLength={1000}
                className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 p-3.5 text-sm text-white placeholder-zinc-500 focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-50 resize-none"
              />
            </div>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-center gap-4 text-xs text-zinc-400">
              <div className="flex items-center gap-1.5">
                <label htmlFor="knowledge-top-k" className="font-medium text-zinc-400">
                  Top Chunks:
                </label>
                <select
                  id="knowledge-top-k"
                  value={topK}
                  onChange={(e) => setTopK(Number(e.target.value))}
                  disabled={loading}
                  className="rounded-lg border border-zinc-700 bg-zinc-800 px-2 py-1 text-xs text-zinc-200 focus:border-indigo-500 focus:outline-none"
                >
                  <option value={3}>3</option>
                  <option value={5}>5</option>
                  <option value={10}>10</option>
                </select>
              </div>

              <div className="flex items-center gap-1.5">
                <label htmlFor="knowledge-threshold" className="font-medium text-zinc-400">
                  Threshold:
                </label>
                <select
                  id="knowledge-threshold"
                  value={similarityThreshold}
                  onChange={(e) => setSimilarityThreshold(Number(e.target.value))}
                  disabled={loading}
                  className="rounded-lg border border-zinc-700 bg-zinc-800 px-2 py-1 text-xs text-zinc-200 focus:border-indigo-500 focus:outline-none"
                >
                  <option value={0.5}>0.5 (Permissive)</option>
                  <option value={0.6}>0.6 (Standard)</option>
                  <option value={0.7}>0.7 (Strict)</option>
                </select>
              </div>
            </div>

            <div className="flex items-center gap-2">
              {(query || result || error) && (
                <button
                  type="button"
                  id="knowledge-reset-btn"
                  onClick={handleReset}
                  disabled={loading}
                  className="px-3 py-2 rounded-xl border border-zinc-700/80 bg-zinc-800/80 text-xs font-semibold text-zinc-300 hover:bg-zinc-700 transition-colors disabled:opacity-50"
                >
                  Clear
                </button>
              )}

              <button
                id="knowledge-query-submit-btn"
                type="submit"
                disabled={loading || query.trim().length < 3}
                className="px-5 py-2 rounded-xl bg-indigo-600 text-xs font-semibold text-white shadow-lg shadow-indigo-600/30 hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/40 disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 transition-all"
              >
                {loading ? (
                  <>
                    <div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                    <span>Synthesizing...</span>
                  </>
                ) : (
                  <>
                    <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeWidth="2"
                        d="M13 10V3L4 14h7v7l9-11h-7z"
                      />
                    </svg>
                    <span>Ask Knowledge Base</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </form>

        {loading && (
          <div className="mt-6 p-4 rounded-xl border border-indigo-500/20 bg-indigo-500/5 flex items-center gap-3">
            <div className="w-4 h-4 border-2 border-indigo-500 border-t-transparent rounded-full animate-spin shrink-0" />
            <p className="text-xs text-indigo-300">
              Retrieving vector chunks, evaluating similarity threshold, and generating evidence-grounded response via LCEL...
            </p>
          </div>
        )}

        {error && (
          <div
            id="knowledge-query-error"
            role="alert"
            className="mt-6 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-300 flex items-start gap-3"
          >
            <svg className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <div className="flex-1">
              <span className="font-semibold">Query Error:</span> {error}
            </div>
            <button
              id="knowledge-retry-btn"
              type="button"
              onClick={() => handleQuery()}
              className="px-2.5 py-1 rounded bg-rose-500/20 text-rose-200 hover:bg-rose-500/30 font-medium"
            >
              Retry
            </button>
          </div>
        )}
      </div>

      {/* Response Display Card */}
      {result && (
        <div id="knowledge-response-card" className="space-y-6">
          <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-6 backdrop-blur-xl">
            {/* Header: Grounded status badge and Model badge */}
            <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-zinc-800/80">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-zinc-400">Status:</span>
                {result.grounded && !result.missing_evidence ? (
                  <span
                    id="grounded-status-badge"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
                  >
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                    Grounded in Operational Evidence
                  </span>
                ) : (
                  <span
                    id="insufficient-evidence-badge"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20"
                  >
                    <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
                    Insufficient Operational Evidence
                  </span>
                )}
              </div>

              <div className="flex items-center gap-2">
                <span
                  id="knowledge-model-badge"
                  className="px-2.5 py-1 rounded-md text-xs font-mono font-medium bg-zinc-800 text-zinc-300 border border-zinc-700/60"
                >
                  Provider: {result.model}
                </span>
                <span className="text-xs text-zinc-400">
                  {result.citations.length} {result.citations.length === 1 ? "source citation" : "source citations"}
                </span>
              </div>
            </div>

            {/* Insufficient Evidence Warning Card */}
            {(result.missing_evidence || !result.grounded) && (
              <div
                id="knowledge-insufficient-evidence-card"
                className="mt-4 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-amber-200 flex items-start gap-3"
              >
                <svg className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="2"
                    d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"
                  />
                </svg>
                <div className="leading-relaxed">
                  <span className="font-semibold block mb-0.5">Strict Hallucination Prevention Triggered</span>
                  No indexed operational runbooks or procedure chunks matched this query above the similarity threshold ({similarityThreshold}).
                  To prevent erroneous recovery actions during live production incidents, the model explicitly refuses to fabricate instructions without verified source evidence.
                </div>
              </div>
            )}

            {/* Answer Content */}
            <div className="mt-5">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2">Synthesized Answer</h3>
              <div
                id="knowledge-answer-text"
                className="p-4 rounded-xl bg-zinc-800/40 border border-zinc-800 text-sm text-zinc-100 leading-relaxed whitespace-pre-line"
              >
                {result.answer}
              </div>
            </div>
          </div>

          {/* Citations Section */}
          {result.citations && result.citations.length > 0 && (
            <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-6 backdrop-blur-xl" id="knowledge-citations-list">
              <div className="flex items-center justify-between pb-4 border-b border-zinc-800/80">
                <h3 className="text-sm font-bold text-white flex items-center gap-2">
                  <svg className="w-4 h-4 text-indigo-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth="2"
                      d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
                    />
                  </svg>
                  Source Citations ({result.citations.length})
                </h3>
                <span className="text-[11px] text-zinc-400 font-mono">
                  pgvector similarity cosine distance
                </span>
              </div>

              <div className="mt-4 space-y-4">
                {result.citations.map((c, idx) => (
                  <div
                    key={idx}
                    id={`citation-card-${idx}`}
                    className="p-4 rounded-xl bg-zinc-800/30 border border-zinc-800 hover:border-zinc-700/80 transition-colors"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                      <div className="flex items-center gap-2">
                        <span className="w-5 h-5 rounded-full bg-indigo-500/20 text-indigo-400 flex items-center justify-center text-[10px] font-bold">
                          {idx + 1}
                        </span>
                        <span id={`citation-doc-title-${idx}`} className="font-semibold text-xs text-zinc-200">
                          {c.document_title}
                        </span>
                        <span
                          id={`citation-chunk-index-${idx}`}
                          className="px-2 py-0.5 rounded text-[10px] font-mono font-medium bg-zinc-800 text-zinc-400 border border-zinc-700/60"
                        >
                          Chunk #{c.chunk_index}
                        </span>
                      </div>

                      <span
                        id={`citation-score-${idx}`}
                        className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
                      >
                        Score: {(c.score * 100).toFixed(1)}% Match
                      </span>
                    </div>

                    <div
                      id={`citation-snippet-${idx}`}
                      className="p-3 rounded-lg bg-zinc-900/60 border border-zinc-800/80 text-xs text-zinc-300 font-mono leading-relaxed whitespace-pre-wrap"
                    >
                      {c.snippet}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Recent Workspace Q&A History */}
      {history.length > 0 && (
        <div
          id="knowledge-history-section"
          className="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-6 backdrop-blur-xl"
        >
          <div className="flex items-center justify-between pb-4 border-b border-zinc-800/80">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <svg className="w-4 h-4 text-indigo-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
                />
              </svg>
              Recent Workspace Queries ({history.length})
            </h3>
            <span className="text-[11px] text-zinc-400">Persisted in workspace evaluations</span>
          </div>
          <div className="mt-4 space-y-2.5">
            {history.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setQuery(item.query);
                  if (item.answer) {
                    setResult({
                      query: item.query,
                      answer: item.answer,
                      grounded: item.grounded,
                      citations: item.citations || [],
                      missing_evidence: item.missing_evidence,
                      model: item.model,
                    });
                  }
                }}
                className="w-full text-left p-3.5 rounded-xl bg-zinc-800/30 border border-zinc-800/80 hover:border-indigo-500/40 hover:bg-zinc-800/50 transition-all flex items-center justify-between gap-3"
              >
                <div className="min-w-0 flex-1">
                  <p className="text-xs font-medium text-zinc-200 truncate">{item.query}</p>
                  {item.answer && (
                    <p className="text-[11px] text-zinc-400 truncate mt-0.5">{item.answer}</p>
                  )}
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                      item.grounded && !item.missing_evidence
                        ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20"
                        : "bg-amber-500/10 text-amber-400 border-amber-500/20"
                    }`}
                  >
                    {item.grounded && !item.missing_evidence ? "Grounded" : "Ungrounded"}
                  </span>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
