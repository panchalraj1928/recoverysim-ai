"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { clearLocalSession, getCurrentSession, refreshSession, signOut } from "@/lib/supabase/auth";
import { apiClient, ApiError } from "@/lib/api/client";
import type { Session } from "@supabase/supabase-js";
import DocumentLibrary from "./components/DocumentLibrary";
import KnowledgeQuery from "./components/KnowledgeQuery";

interface WorkspaceInfo {
  id: string;
  name: string;
  slug?: string;
  created_at?: string;
}

interface CurrentUser {
  id: string;
  email: string;
  role: string;
  workspace_id: string;
  full_name?: string;
}

export default function DashboardPage() {
  const router = useRouter();
  const [session, setSession] = useState<Session | null>(null);
  const [currentUser, setCurrentUser] = useState<CurrentUser | null>(null);
  const [workspace, setWorkspace] = useState<WorkspaceInfo | null>(null);
  const [documentCount, setDocumentCount] = useState<number>(0);
  const [activeTab, setActiveTab] = useState<"query" | "documents" | "security">("query");
  const [loading, setLoading] = useState(true);
  const [redirecting, setRedirecting] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [retryCount, setRetryCount] = useState(0);

  const handleDocumentCountChange = useCallback((cnt: number) => {
    setDocumentCount(cnt);
  }, []);

  useEffect(() => {
    async function loadData() {
      try {
        const s = await getCurrentSession();
        if (!s) {
          setRedirecting(true);
          router.replace("/login");
          return;
        }
        setSession(s);

        // Fetch user profile from backend
        try {
          const userRes = await apiClient.get<CurrentUser>("/users/me");
          if (!userRes || !userRes.workspace_id) {
            setRedirecting(true);
            router.replace("/onboarding");
            return;
          }
          setBackendError(null);
          setCurrentUser(userRes);

          // Fetch current workspace info
          try {
            const wsRes = await apiClient.get<WorkspaceInfo>("/workspaces/current");
            if (wsRes) {
              setWorkspace(wsRes);
            }
          } catch (wsErr) {
            console.warn("Could not retrieve /workspaces/current:", wsErr);
          }
        } catch (apiErr: unknown) {
          const isUserNotFound =
            apiErr instanceof ApiError &&
            apiErr.status === 401 &&
            apiErr.message.includes("User associated with this token does not exist");

          if (isUserNotFound) {
            console.warn(
              "User has no active application profile or workspace, redirecting to onboarding."
            );
            setRedirecting(true);
            router.replace("/onboarding");
            return;
          }

          if (apiErr instanceof ApiError && (apiErr.status === 401 || apiErr.status === 403)) {
            console.warn(
              "Dashboard profile authentication failed; clearing stale session and redirecting to login.",
              { status: apiErr.status, message: apiErr.message }
            );
            clearLocalSession();
            setRedirecting(true);
            router.replace("/login");
            return;
          }

          const errMsg =
            apiErr instanceof ApiError
              ? `Backend returned HTTP ${apiErr.status}: ${apiErr.message}`
              : apiErr instanceof Error
                ? apiErr.message
                : "Could not reach the RecoverySim AI backend API.";
          console.error("Dashboard backend service error on /users/me:", apiErr);
          setBackendError(errMsg);
          return;
        }
      } catch (err) {
        console.warn("Dashboard initialization error:", err);
        clearLocalSession();
        setRedirecting(true);
        router.replace("/login");
      } finally {
        setLoading(false);
      }
    }

    loadData();
  }, [router, retryCount]);

  function handleRetryConnection() {
    setLoading(true);
    setBackendError(null);
    setRetryCount((prev) => prev + 1);
  }

  async function handleRefreshSession() {
    setRefreshing(true);
    setStatusMessage(null);
    try {
      const refreshed = await refreshSession();
      if (refreshed) {
        setSession(refreshed);
        setStatusMessage("Session refreshed successfully! JWT tokens verified.");
      } else {
        setStatusMessage("Session expired. Please sign in again.");
        setTimeout(() => router.replace("/login"), 1500);
      }
    } catch (err) {
      setStatusMessage(
        `Session refresh failed: ${err instanceof Error ? err.message : "Unknown error"}`
      );
    } finally {
      setRefreshing(false);
    }
  }

  async function handleSignOut() {
    await signOut();
    router.replace("/login");
  }

  if (loading || redirecting) {
    return (
      <div className="flex flex-1 items-center justify-center min-h-[70vh]">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 border-2 border-indigo-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-sm text-zinc-400">
            {redirecting ? "Redirecting to resilient workspace..." : "Loading resilient workspace..."}
          </p>
        </div>
      </div>
    );
  }

  if (backendError) {
    return (
      <div className="flex flex-1 items-center justify-center min-h-[70vh] p-6">
        <div className="w-full max-w-lg rounded-2xl border border-rose-500/30 bg-zinc-900/70 p-8 shadow-2xl backdrop-blur-xl space-y-5">
          <div className="flex items-start gap-3">
            <div className="h-10 w-10 rounded-xl bg-rose-500/10 border border-rose-500/30 flex items-center justify-center shrink-0">
              <svg
                className="w-5 h-5 text-rose-400"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"
                />
              </svg>
            </div>
            <div>
              <h2 className="text-lg font-bold text-white">Backend Service Error</h2>
              <p className="text-xs text-zinc-400 mt-1">
                Your authentication session is active, but the backend API returned a server error while loading your profile.
              </p>
            </div>
          </div>

          <div className="rounded-xl bg-zinc-950/80 border border-zinc-800 p-3.5 text-xs font-mono text-rose-300 break-words">
            {backendError}
          </div>

          <div className="flex items-center justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={handleSignOut}
              className="px-4 py-2 rounded-xl border border-zinc-700 bg-zinc-800/80 text-xs font-semibold text-zinc-300 hover:bg-zinc-700 transition-colors"
            >
              Sign Out
            </button>
            <button
              type="button"
              onClick={handleRetryConnection}
              className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white shadow-lg shadow-indigo-600/30 transition-colors"
            >
              Retry Connection
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!currentUser) {
    return null;
  }

  return (
    <div className="flex flex-1 flex-col min-h-screen bg-zinc-950">
      {/* Top Navbar */}
      <header className="border-b border-zinc-800 bg-zinc-900/50 backdrop-blur-xl sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Link href="/" className="flex items-center gap-2">
              <div className="h-8 w-8 rounded-lg bg-indigo-600 flex items-center justify-center font-bold text-white text-sm shadow-md shadow-indigo-600/30">
                R
              </div>
              <span className="font-bold text-white tracking-tight">RecoverySim AI</span>
            </Link>
            <span className="hidden sm:inline-block px-2 py-0.5 rounded text-xs font-medium bg-zinc-800 text-zinc-400">
              Disaster Recovery RAG
            </span>
          </div>

          <div className="flex items-center gap-3">
            <button
              id="refresh-session-btn"
              onClick={handleRefreshSession}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-zinc-700 bg-zinc-800/80 text-xs font-medium text-zinc-200 hover:bg-zinc-700 transition-colors disabled:opacity-50"
            >
              {refreshing ? (
                <div className="w-3.5 h-3.5 border-2 border-zinc-200 border-t-transparent rounded-full animate-spin" />
              ) : (
                <svg
                  className="w-3.5 h-3.5 text-zinc-400"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="2"
                    d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
                  />
                </svg>
              )}
              <span>Refresh Session</span>
            </button>

            <button
              id="dashboard-logout-btn"
              onClick={handleSignOut}
              className="px-3 py-1.5 rounded-lg bg-rose-600/20 border border-rose-500/30 text-rose-300 hover:bg-rose-600/30 text-xs font-semibold transition-colors"
            >
              Sign Out
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 flex-1 w-full space-y-6">
        {statusMessage && (
          <div
            id="dashboard-status-banner"
            role="status"
            className="rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-4 text-sm text-indigo-300 flex items-center justify-between"
          >
            <span>{statusMessage}</span>
            <button
              onClick={() => setStatusMessage(null)}
              className="text-indigo-400 hover:text-indigo-200 text-xs"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* User & Auth Summary Banner */}
        <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-6 backdrop-blur-xl">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-bold text-white">
                  {workspace ? workspace.name : "Active Disaster Recovery Workspace"}
                </h1>
                <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                  Isolated Workspace
                </span>
              </div>
              <p className="text-xs text-zinc-400 mt-1">
                Authenticated session protected with server-enforced workspace authorization and vector retrieval isolation.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <Link
                href="/onboarding"
                className="px-3.5 py-2 rounded-xl bg-zinc-800 hover:bg-zinc-700 text-xs font-medium text-zinc-200 transition-colors"
              >
                + Manage Workspaces
              </Link>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mt-6 pt-6 border-t border-zinc-800/80">
            <div className="p-3.5 rounded-xl bg-zinc-800/40 border border-zinc-800">
              <span className="text-[11px] text-zinc-400 uppercase tracking-wider font-semibold">
                User Identity
              </span>
              <p className="text-sm font-medium text-white mt-1 truncate">
                {currentUser?.email || session?.user?.email || "—"}
              </p>
              <p className="text-[11px] text-zinc-400 font-mono mt-0.5 truncate">
                UID: {currentUser?.id || session?.user?.id || "—"}
              </p>
            </div>

            <div className="p-3.5 rounded-xl bg-zinc-800/40 border border-zinc-800">
              <span className="text-[11px] text-zinc-400 uppercase tracking-wider font-semibold">
                Internal Role
              </span>
              <p className="text-sm font-medium text-indigo-400 mt-1 uppercase">
                {currentUser?.role ?? "Operator"}
              </p>
              <p className="text-[11px] text-zinc-400 font-mono mt-0.5 truncate">
                Full Name: {currentUser?.full_name || "Engineer"}
              </p>
            </div>

            <div className="p-3.5 rounded-xl bg-zinc-800/40 border border-zinc-800">
              <span className="text-[11px] text-zinc-400 uppercase tracking-wider font-semibold">
                Workspace Scope
              </span>
              <p className="text-sm font-medium text-emerald-400 mt-1 truncate">
                {workspace?.name || `WS-${currentUser?.workspace_id?.slice(0, 8)}`}
              </p>
              <p className="text-[11px] text-zinc-400 font-mono mt-0.5 truncate">
                WSID: {currentUser?.workspace_id ?? "—"}
              </p>
            </div>

            <div className="p-3.5 rounded-xl bg-zinc-800/40 border border-zinc-800">
              <span className="text-[11px] text-zinc-400 uppercase tracking-wider font-semibold">
                RAG Embedding Model
              </span>
              <p className="text-sm font-medium text-cyan-400 mt-1">
                Deterministic 1536-dim
              </p>
              <p className="text-[11px] text-zinc-400 font-mono mt-0.5">
                Cosine Similarity Threshold: 0.6
              </p>
            </div>
          </div>
        </div>

        {/* Dashboard Navigation Tabs */}
        <div className="flex items-center gap-2 border-b border-zinc-800 pb-2">
          <button
            id="tab-knowledge-query"
            type="button"
            onClick={() => setActiveTab("query")}
            className={`inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-xl transition-all ${
              activeTab === "query"
                ? "bg-indigo-600 text-white shadow-lg shadow-indigo-600/30"
                : "text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800/60"
            }`}
          >
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z" />
            </svg>
            <span>RAG Knowledge Assistant</span>
          </button>

          <button
            id="tab-document-library"
            type="button"
            onClick={() => setActiveTab("documents")}
            className={`inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-xl transition-all ${
              activeTab === "documents"
                ? "bg-indigo-600 text-white shadow-lg shadow-indigo-600/30"
                : "text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800/60"
            }`}
          >
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253" />
            </svg>
            <span>Runbook Library</span>
            {documentCount > 0 && (
              <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-zinc-900/60 text-zinc-300">
                {documentCount}
              </span>
            )}
          </button>

          <button
            id="tab-security-overview"
            type="button"
            onClick={() => setActiveTab("security")}
            className={`inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-xl transition-all ${
              activeTab === "security"
                ? "bg-indigo-600 text-white shadow-lg shadow-indigo-600/30"
                : "text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800/60"
            }`}
          >
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
            </svg>
            <span>Security & Chaos Engine</span>
          </button>
        </div>

        {/* Tab 1: Knowledge Query (RAG) */}
        {activeTab === "query" && <KnowledgeQuery />}

        {/* Tab 2: Document Library */}
        {activeTab === "documents" && (
          <DocumentLibrary onDocumentCountChange={handleDocumentCountChange} />
        )}

        {/* Tab 3: Security & Chaos Overview */}
        {activeTab === "security" && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-6 backdrop-blur-xl">
              <h2 className="text-base font-semibold text-white flex items-center gap-2">
                <svg
                  className="w-5 h-5 text-indigo-400"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="2"
                    d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"
                  />
                </svg>
                Enforced Security Controls
              </h2>
              <ul className="mt-4 space-y-3 text-sm text-zinc-400">
                <li className="flex items-center gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                  <span>JWT cryptographic token validation (RS256/JWKS & HS256)</span>
                </li>
                <li className="flex items-center gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                  <span>Strict workspace-scoped vector retrieval (<code className="text-zinc-300">workspace_id</code> server-derived)</span>
                </li>
                <li className="flex items-center gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                  <span>PostgreSQL RLS with discrete SELECT, INSERT, UPDATE, DELETE policies</span>
                </li>
                <li className="flex items-center gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                  <span>Transaction-local isolation (<code className="text-zinc-300">app.current_user_id</code>)</span>
                </li>
              </ul>
            </div>

            <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-6 backdrop-blur-xl">
              <h2 className="text-base font-semibold text-white flex items-center gap-2">
                <svg
                  className="w-5 h-5 text-indigo-400"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="2"
                    d="M13 10V3L4 14h7v7l9-11h-7z"
                  />
                </svg>
                Chaos & Recovery Engine
              </h2>
              <div className="mt-4 p-4 rounded-xl bg-zinc-800/30 border border-zinc-800 text-sm">
                <p className="text-zinc-300">
                  Workspace resources are ready for chaos injection and recovery simulation drills.
                </p>
                <div className="mt-3 flex items-center gap-3">
                  <span className="text-xs text-zinc-400">Simulation Status:</span>
                  <span className="px-2 py-0.5 rounded text-xs font-semibold bg-emerald-500/10 text-emerald-400">
                    Ready (Standby)
                  </span>
                </div>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
