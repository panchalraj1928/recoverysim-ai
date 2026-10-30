"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { clearLocalSession, getCurrentSession, signInWithEmail } from "@/lib/supabase/auth";
import { isSupabaseConfigured } from "@/lib/supabase/config";
import { apiClient, ApiError } from "@/lib/api/client";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);

  const [authMode, setAuthMode] = useState<"local" | "supabase">(() =>
    isSupabaseConfigured() ? "supabase" : "local"
  );

  // Check if session already exists
  useEffect(() => {
    async function checkExistingAuth() {
      try {
        const session = await getCurrentSession();
        if (session) {
          try {
            const profile = await apiClient.get<{ workspace_id?: string }>("/users/me");
            if (profile && profile.workspace_id) {
              router.replace("/dashboard");
              return;
            }
            router.replace("/onboarding");
            return;
          } catch (profileErr: unknown) {
            const isUserNotFound =
              profileErr instanceof ApiError &&
              profileErr.status === 401 &&
              profileErr.message.includes("User associated with this token does not exist");

            if (isUserNotFound) {
              router.replace("/onboarding");
              return;
            }
            if (profileErr instanceof ApiError && profileErr.status >= 500) {
              setError(`Backend service error (HTTP ${profileErr.status}): ${profileErr.message}`);
              return;
            }
            // Invalid, expired, or mismatched token -> purge stale local session and stay on login page
            clearLocalSession();
          }
        }
      } catch (err) {
        console.warn("Session check warning:", err);
        clearLocalSession();
      } finally {
        setCheckingSession(false);
      }
    }
    checkExistingAuth();
  }, [router]);

  async function handleLogin(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) {
      setError("Please enter both your email and password.");
      return;
    }

    setLoading(true);
    try {
      let res;
      if (authMode === "local") {
        const { signInLocal } = await import("@/lib/supabase/auth");
        res = await signInLocal(trimmedEmail, password);
      } else {
        res = await signInWithEmail(trimmedEmail, password);
      }

      const { user, session, error: authError } = res;

      if (authError) {
        if (authError.message.toLowerCase().includes("email not confirmed")) {
          setError(
            "Your email has not been verified yet. Please check your inbox and click the confirmation link before signing in."
          );
        } else if (authError.message.toLowerCase().includes("invalid")) {
          setError("Invalid email or password. Please verify your credentials and try again.");
        } else {
          setError(authError.message || "Failed to sign in. Please try again.");
        }
        return;
      }

      if (session || user) {
        try {
          const profile = await apiClient.get<{ workspace_id?: string }>("/users/me");
          if (profile && profile.workspace_id) {
            router.push("/dashboard");
          } else {
            router.push("/onboarding");
          }
        } catch (profileErr: unknown) {
          const isUserNotFound =
            profileErr instanceof ApiError &&
            profileErr.status === 401 &&
            profileErr.message.includes("User associated with this token does not exist");

          if (isUserNotFound) {
            router.push("/onboarding");
          } else {
            const message = profileErr instanceof Error ? profileErr.message : "Failed to verify user profile.";
            setError(message);
          }
        }
      }
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "An unexpected error occurred.";
      setError(message);
    } finally {
      setLoading(false);
    }
  }

  if (checkingSession) {
    return (
      <div className="flex flex-1 items-center justify-center min-h-[60vh]">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 border-2 border-indigo-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-sm text-zinc-400">Verifying session...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-1 items-center justify-center p-6 sm:p-12">
      <div className="w-full max-w-md">
        {/* Header */}
        <div className="text-center mb-8">
          <Link
            href="/"
            className="inline-flex items-center gap-2 mb-4 group transition-transform hover:scale-105"
          >
            <div className="h-9 w-9 rounded-xl bg-gradient-to-tr from-indigo-600 via-indigo-500 to-cyan-400 flex items-center justify-center shadow-lg shadow-indigo-500/20">
              <span className="font-bold text-white text-base">R</span>
            </div>
            <span className="text-xl font-bold tracking-tight text-white group-hover:text-indigo-400 transition-colors">
              RecoverySim <span className="text-indigo-400 font-mono text-sm">AI</span>
            </span>
          </Link>
          <h1 className="text-2xl font-bold tracking-tight text-white">Welcome back</h1>
          <p className="text-sm text-zinc-400 mt-1">
            Sign in to access your disaster recovery workspaces
          </p>
        </div>

        {/* Card */}
        <div className="rounded-2xl border border-zinc-800 bg-zinc-900/60 p-8 shadow-2xl backdrop-blur-xl">
          {error && (
            <div
              id="login-error-alert"
              role="alert"
              className="mb-6 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300 flex items-start gap-3"
            >
              <svg
                className="w-5 h-5 text-rose-400 shrink-0 mt-0.5"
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
              <div className="flex-1 leading-relaxed">{error}</div>
            </div>
          )}

          {/* Auth Mode Toggle */}
          <div className="mb-6 flex rounded-xl bg-zinc-800/80 p-1 border border-zinc-700/60">
            <button
              type="button"
              id="login-auth-mode-local"
              onClick={() => setAuthMode("local")}
              className={`flex-1 py-1.5 text-xs font-semibold rounded-lg transition-all ${
                authMode === "local"
                  ? "bg-indigo-600 text-white shadow-md shadow-indigo-600/30"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              Local Backend JWT
            </button>
            <button
              type="button"
              id="login-auth-mode-supabase"
              onClick={() => {
                setAuthMode("supabase");
                clearLocalSession();
              }}
              className={`flex-1 py-1.5 text-xs font-semibold rounded-lg transition-all ${
                authMode === "supabase"
                  ? "bg-indigo-600 text-white shadow-md shadow-indigo-600/30"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              Supabase Cloud
            </button>
          </div>

          <form onSubmit={handleLogin} className="space-y-5">
            <div>
              <label
                htmlFor="login-email"
                className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2"
              >
                Email Address
              </label>
              <input
                id="login-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@company.com"
                className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 px-4 py-3 text-sm text-white placeholder-zinc-500 transition-all focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>

            <div>
              <div className="flex items-center justify-between mb-2">
                <label
                  htmlFor="login-password"
                  className="block text-xs font-semibold uppercase tracking-wider text-zinc-400"
                >
                  Password
                </label>
              </div>
              <input
                id="login-password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••••"
                className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 px-4 py-3 text-sm text-white placeholder-zinc-500 transition-all focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>

            <button
              id="login-submit-btn"
              type="submit"
              disabled={loading}
              className="w-full rounded-xl bg-indigo-600 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/30 transition-all hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/40 disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
            >
              {loading ? (
                <>
                  <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>Signing In...</span>
                </>
              ) : (
                <span>Sign In</span>
              )}
            </button>
          </form>

          <div className="mt-6 border-t border-zinc-800 pt-6 text-center text-sm text-zinc-400">
            Don&apos;t have an account?{" "}
            <Link
              href="/signup"
              className="font-medium text-indigo-400 hover:text-indigo-300 underline underline-offset-4 transition-colors"
            >
              Create one now
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
