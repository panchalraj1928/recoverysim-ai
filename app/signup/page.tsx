"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { clearLocalSession, getCurrentSession, signUpWithEmail } from "@/lib/supabase/auth";
import { isSupabaseConfigured } from "@/lib/supabase/config";
import { apiClient, ApiError } from "@/lib/api/client";

export default function SignupPage() {
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [verificationSent, setVerificationSent] = useState(false);
  const [checkingSession, setCheckingSession] = useState(true);
  const [authMode, setAuthMode] = useState<"local" | "supabase">(() =>
    isSupabaseConfigured() ? "supabase" : "local"
  );

  // Check if a verified session already exists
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
            // Invalid or stale token -> clear local session and remain on signup page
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

  async function handleSignup(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);

    const trimmedName = fullName.trim();
    const trimmedEmail = email.trim();

    if (!trimmedName || !trimmedEmail || !password) {
      setError("Please fill out all required fields.");
      return;
    }

    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }

    if (password !== confirmPassword) {
      setError("Passwords do not match. Please verify and re-enter.");
      return;
    }

    setLoading(true);
    try {
      if (authMode === "local") {
        const { signUpLocal } = await import("@/lib/supabase/auth");
        const { session, error: authError } = await signUpLocal(
          trimmedEmail,
          password,
          trimmedName,
          workspaceName.trim() || undefined
        );

        if (authError) {
          if (authError.message.toLowerCase().includes("already exists")) {
            setError("An account with this email already exists. Please sign in instead.");
          } else {
            setError(authError.message || "Failed to create account. Please try again.");
          }
          return;
        }

        if (session) {
          router.push("/dashboard");
        }
      } else {
        clearLocalSession();
        const { user, session, error: authError } = await signUpWithEmail(
          trimmedEmail,
          password,
          trimmedName,
          workspaceName.trim() || undefined
        );

        if (authError) {
          const lowerMsg = authError.message.toLowerCase();
          if (
            lowerMsg.includes("user already registered") ||
            lowerMsg.includes("already exists")
          ) {
            setError("An account with this email already exists. Please sign in instead.");
          } else {
            setError(authError.message || "Failed to create account. Please try again.");
          }
          return;
        }

        if (session) {
          // Session active immediately (e.g. auto-confirm enabled in dev/staging)
          router.push("/onboarding");
        } else if (user) {
          // Email verification required
          setVerificationSent(true);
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
          <p className="text-sm text-zinc-400">Loading...</p>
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
          <h1 className="text-2xl font-bold tracking-tight text-white">Create an account</h1>
          <p className="text-sm text-zinc-400 mt-1">
            Build resilience against catastrophic cloud disruptions
          </p>
        </div>

        {/* Card */}
        <div className="rounded-2xl border border-zinc-800 bg-zinc-900/60 p-8 shadow-2xl backdrop-blur-xl">
          {verificationSent ? (
            <div id="email-verification-card" className="text-center space-y-5">
              <div className="mx-auto w-14 h-14 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center text-indigo-400">
                <svg
                  className="w-7 h-7"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="2"
                    d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"
                  />
                </svg>
              </div>

              <div>
                <h2 className="text-lg font-semibold text-white">Verification Link Sent</h2>
                <p className="text-sm text-zinc-400 mt-2 leading-relaxed">
                  We&apos;ve sent a confirmation email to{" "}
                  <span className="font-medium text-white">{email}</span>. Please click the link
                  in the email to verify your address, then sign in to set up your workspace.
                </p>
              </div>

              <div className="pt-4 border-t border-zinc-800">
                <Link
                  id="verification-goto-login-btn"
                  href="/login"
                  className="inline-flex w-full items-center justify-center rounded-xl bg-indigo-600 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/30 transition-all hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
                >
                  Proceed to Sign In
                </Link>
              </div>
            </div>
          ) : (
            <>
              {error && (
                <div
                  id="signup-error-alert"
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
                  <div className="flex-1 leading-relaxed space-y-2">
                    <div>{error}</div>
                    {authMode === "supabase" &&
                      error.toLowerCase().includes("rate limit") && (
                        <div className="flex flex-wrap gap-2 pt-1">
                          <button
                            type="button"
                            onClick={() => {
                              setAuthMode("local");
                              setError(null);
                            }}
                            className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 transition-colors"
                          >
                            Switch to Local Backend JWT
                          </button>
                          <Link
                            href="/login"
                            className="rounded-lg border border-zinc-700 bg-zinc-800/80 px-3 py-1.5 text-xs font-semibold text-zinc-200 hover:bg-zinc-700 transition-colors"
                          >
                            Sign In Instead
                          </Link>
                        </div>
                      )}
                  </div>
                </div>
              )}

              {/* Auth Mode Toggle */}
              <div className="mb-6 flex rounded-xl bg-zinc-800/80 p-1 border border-zinc-700/60">
                <button
                  type="button"
                  id="signup-auth-mode-local"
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
                  id="signup-auth-mode-supabase"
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

              <form onSubmit={handleSignup} className="space-y-4">
                <div>
                  <label
                    htmlFor="signup-name"
                    className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2"
                  >
                    Full Name
                  </label>
                  <input
                    id="signup-name"
                    type="text"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Alice Engineer"
                    className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 px-4 py-3 text-sm text-white placeholder-zinc-500 transition-all focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                  />
                </div>

                <div>
                  <label
                    htmlFor="signup-workspace-name"
                    className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2"
                  >
                    Workspace Organization Name (Optional)
                  </label>
                  <input
                    id="signup-workspace-name"
                    type="text"
                    value={workspaceName}
                    onChange={(e) => setWorkspaceName(e.target.value)}
                    placeholder="e.g. Resilient Corp Ops"
                    className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 px-4 py-3 text-sm text-white placeholder-zinc-500 transition-all focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                  />
                </div>

                <div>
                  <label
                    htmlFor="signup-email"
                    className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2"
                  >
                    Work Email
                  </label>
                  <input
                    id="signup-email"
                    type="email"
                    autoComplete="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="alice@company.com"
                    className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 px-4 py-3 text-sm text-white placeholder-zinc-500 transition-all focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                  />
                </div>

                <div>
                  <label
                    htmlFor="signup-password"
                    className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2"
                  >
                    Password (Min 8 Characters)
                  </label>
                  <input
                    id="signup-password"
                    type="password"
                    autoComplete="new-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••••••"
                    className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 px-4 py-3 text-sm text-white placeholder-zinc-500 transition-all focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                  />
                </div>

                <div>
                  <label
                    htmlFor="signup-confirm-password"
                    className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2"
                  >
                    Confirm Password
                  </label>
                  <input
                    id="signup-confirm-password"
                    type="password"
                    autoComplete="new-password"
                    required
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="••••••••••••"
                    className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 px-4 py-3 text-sm text-white placeholder-zinc-500 transition-all focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                  />
                </div>

                <button
                  id="signup-submit-btn"
                  type="submit"
                  disabled={loading}
                  className="w-full rounded-xl bg-indigo-600 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/30 transition-all hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/40 disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 mt-2"
                >
                  {loading ? (
                    <>
                      <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                      <span>Creating Account...</span>
                    </>
                  ) : (
                    <span>Create Account</span>
                  )}
                </button>
              </form>

              <div className="mt-6 border-t border-zinc-800 pt-6 text-center text-sm text-zinc-400">
                Already have an account?{" "}
                <Link
                  href="/login"
                  className="font-medium text-indigo-400 hover:text-indigo-300 underline underline-offset-4 transition-colors"
                >
                  Sign in
                </Link>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
