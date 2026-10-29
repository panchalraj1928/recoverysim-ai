"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { clearLocalSession, getCurrentSession, getSupabaseSession, signOut } from "@/lib/supabase/auth";
import { apiClient, ApiError } from "@/lib/api/client";

interface OnboardingResponse {
  user_id: string;
  workspace_id: string;
  workspace_name: string;
  workspace_slug: string;
  role: string;
  email: string;
  already_onboarded: boolean;
}

export default function OnboardingPage() {
  const router = useRouter();
  const [workspaceName, setWorkspaceName] = useState("");
  const [workspaceSlug, setWorkspaceSlug] = useState("");
  const [slugManuallyEdited, setSlugManuallyEdited] = useState(false);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);

  useEffect(() => {
    async function verifyUser() {
      try {
        // If a Supabase session exists, ensure any stale local session is cleared
        // so that onboarding strictly uses the Supabase session token
        const supaSession = await getSupabaseSession();
        if (supaSession) {
          clearLocalSession();
        }

        const session = await getCurrentSession();
        if (!session) {
          router.replace("/login");
          return;
        }
        setUserEmail(session.user?.email ?? null);
        const metaWorkspaceName = session.user?.user_metadata?.workspace_name;
        if (typeof metaWorkspaceName === "string" && metaWorkspaceName.trim()) {
          const initialName = metaWorkspaceName.trim();
          setWorkspaceName(initialName);
          setWorkspaceSlug(
            initialName
              .toLowerCase()
              .replace(/[^a-z0-9]+/g, "-")
              .replace(/(^-|-$)/g, "")
          );
        }

        // If the user already has a provisioned workspace, redirect directly to dashboard
        try {
          const profile = await apiClient.get<{ workspace_id?: string }>("/users/me");
          if (profile && profile.workspace_id) {
            router.replace("/dashboard");
            return;
          }
        } catch (profileErr: unknown) {
          const isUserNotFound =
            profileErr instanceof ApiError &&
            profileErr.status === 401 &&
            profileErr.message.includes("User associated with this token does not exist");

          if (!isUserNotFound) {
            // Token is invalid, expired, or failed verification -> do not allow onboarding wizard
            console.warn("Session verification failed on onboarding; clearing stale session.");
            clearLocalSession();
            router.replace("/login");
            return;
          }
          // User does not have a workspace yet; proceed with onboarding wizard
        }
      } catch (err) {
        console.warn("Auth verification failed:", err);
        clearLocalSession();
        router.replace("/login");
      } finally {
        setCheckingAuth(false);
      }
    }
    verifyUser();
  }, [router]);

  async function handleCreateWorkspace(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setSuccess(null);

    const trimmedName = workspaceName.trim();
    if (!trimmedName || trimmedName.length < 2) {
      setError("Workspace name must be at least 2 characters.");
      return;
    }

    const trimmedSlug = workspaceSlug.trim().toLowerCase().replace(/(^-|-$)/g, "");
    if (trimmedSlug && trimmedSlug.length < 2) {
      setError("Workspace identifier must be at least 2 characters.");
      return;
    }

    setLoading(true);
    try {
      const payload: { workspace_name: string; workspace_slug?: string } = {
        workspace_name: trimmedName,
      };
      if (trimmedSlug) {
        payload.workspace_slug = trimmedSlug;
      }

      const res = await apiClient.post<OnboardingResponse>("/onboarding/workspace", payload);

      if (res.already_onboarded) {
        setSuccess(`Workspace "${res.workspace_name}" is already active. Redirecting...`);
      } else {
        setSuccess(`Workspace "${res.workspace_name}" created successfully! Redirecting...`);
      }

      setTimeout(() => {
        router.push("/dashboard");
      }, 1200);
    } catch (err: unknown) {
      if (
        err instanceof ApiError &&
        err.status === 403 &&
        err.message.toLowerCase().includes("already exists")
      ) {
        try {
          const linkedProfile = await apiClient.get<{ workspace_id?: string }>("/users/me");
          if (linkedProfile && linkedProfile.workspace_id) {
            setSuccess("Verified account linked to your existing workspace! Redirecting...");
            setTimeout(() => {
              router.push("/dashboard");
            }, 1000);
            return;
          }
        } catch {
          // Fall through to display original error if auto-linking is disabled
        }
      }

      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to create workspace. Please try again.");
      }
    } finally {
      setLoading(false);
    }
  }

  async function handleLogout() {
    await signOut();
    router.replace("/login");
  }

  if (checkingAuth) {
    return (
      <div className="flex flex-1 items-center justify-center min-h-[60vh]">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 border-2 border-indigo-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-sm text-zinc-400">Verifying authenticated user...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-1 items-center justify-center p-6 sm:p-12">
      <div className="w-full max-w-lg">
        {/* Top Navbar / User bar */}
        <div className="flex items-center justify-between mb-8 pb-4 border-b border-zinc-800/80">
          <div className="flex items-center gap-2">
            <div className="h-8 w-8 rounded-lg bg-indigo-600 flex items-center justify-center font-bold text-white text-sm">
              R
            </div>
            <span className="font-semibold text-white text-sm">RecoverySim AI Setup</span>
          </div>
          <div className="flex items-center gap-3 text-xs">
            <span className="text-zinc-400 truncate max-w-[180px]">{userEmail}</span>
            <button
              onClick={handleLogout}
              className="text-zinc-400 hover:text-zinc-200 transition-colors underline"
            >
              Sign Out
            </button>
          </div>
        </div>

        {/* Heading */}
        <div className="text-center mb-8">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 mb-3">
            Initial Organization Setup
          </span>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Create your primary workspace
          </h1>
          <p className="text-sm text-zinc-400 mt-2">
            Workspaces provide multi-tenant isolation, dedicated role-based access, and isolated
            resilience drill tracking.
          </p>
        </div>

        {/* Card */}
        <div className="rounded-2xl border border-zinc-800 bg-zinc-900/60 p-8 shadow-2xl backdrop-blur-xl">
          {error && (
            <div
              id="onboarding-error-alert"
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

          {success && (
            <div
              id="onboarding-success-alert"
              role="status"
              className="mb-6 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-300 flex items-start gap-3"
            >
              <svg
                className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M5 13l4 4L19 7"
                />
              </svg>
              <div className="flex-1 leading-relaxed">{success}</div>
            </div>
          )}

          <form onSubmit={handleCreateWorkspace} className="space-y-5">
            <div>
              <label
                htmlFor="workspace-name"
                className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2"
              >
                Workspace Name <span className="text-rose-400">*</span>
              </label>
              <input
                id="workspace-name"
                type="text"
                required
                value={workspaceName}
                onChange={(e) => {
                  const newName = e.target.value;
                  setWorkspaceName(newName);
                  if (!slugManuallyEdited) {
                    setWorkspaceSlug(
                      newName
                        .toLowerCase()
                        .replace(/[^a-z0-9]+/g, "-")
                        .replace(/(^-|-$)/g, "")
                    );
                  }
                }}
                placeholder="Acme Platform Engineering"
                className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 px-4 py-3 text-sm text-white placeholder-zinc-500 transition-all focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>

            <div>
              <label
                htmlFor="workspace-slug"
                className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2"
              >
                Workspace Identifier (Slug)
              </label>
              <input
                id="workspace-slug"
                type="text"
                value={workspaceSlug}
                onChange={(e) => {
                  const val = e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "");
                  setWorkspaceSlug(val);
                  setSlugManuallyEdited(val.length > 0);
                }}
                placeholder="acme-platform"
                className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 px-4 py-3 text-sm text-white placeholder-zinc-500 transition-all focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 font-mono text-xs"
              />
              <p className="text-xs text-zinc-500 mt-1.5">
                URL identifier used to isolate your organization&apos;s simulation resources.
              </p>
            </div>

            <button
              id="onboarding-submit-btn"
              type="submit"
              disabled={loading || !!success}
              className="w-full rounded-xl bg-indigo-600 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/30 transition-all hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/40 disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 pt-3"
            >
              {loading ? (
                <>
                  <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>Provisioning Workspace...</span>
                </>
              ) : (
                <span>Launch Workspace</span>
              )}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
