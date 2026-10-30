import { AuthChangeEvent, Session, User } from "@supabase/supabase-js";
import { getSupabaseBrowserClient } from "./client";

export interface AuthResponse {
  user: User | null;
  session: Session | null;
  error: Error | null;
}

/**
 * Signs in a user using email and password against Supabase Auth.
 */
export async function signInWithEmail(email: string, password: string): Promise<AuthResponse> {
  const supabase = getSupabaseBrowserClient();
  try {
    const { data, error } = await supabase.auth.signInWithPassword({
      email,
      password,
    });

    if (!error && data?.session) {
      clearLocalSession();
    }

    return {
      user: data?.user ?? null,
      session: data?.session ?? null,
      error: error ? new Error(error.message) : null,
    };
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : "Network error during sign in.";
    return {
      user: null,
      session: null,
      error: new Error(message),
    };
  }
}

/**
 * Extracts a human-readable error message from either the RecoverySim structured error envelope
 * ({ error: { code, message, details } }) or standard FastAPI error payloads ({ detail }).
 */
export function extractAuthErrorMessage(errData: unknown, defaultMessage: string): string {
  if (!errData || typeof errData !== "object") {
    return defaultMessage;
  }

  const record = errData as Record<string, unknown>;

  if ("error" in record && typeof record.error === "object" && record.error !== null) {
    const innerErr = record.error as Record<string, unknown>;
    const details = innerErr.details as Record<string, unknown> | undefined;
    if (details && Array.isArray(details.validation_errors) && details.validation_errors.length > 0) {
      const validationMsgs = details.validation_errors
        .map((v: Record<string, unknown>) =>
          v.field ? `${String(v.field)}: ${String(v.message)}` : String(v.message ?? "")
        )
        .filter(Boolean);
      if (validationMsgs.length > 0) {
        return validationMsgs.join("; ");
      }
    }
    if ("message" in innerErr && innerErr.message) {
      return String(innerErr.message);
    }
  }

  if ("detail" in record && record.detail !== undefined && record.detail !== null) {
    if (Array.isArray(record.detail)) {
      return record.detail
        .map((d: Record<string, unknown>) => (d.msg ? String(d.msg) : JSON.stringify(d)))
        .join("; ");
    }
    return String(record.detail);
  }

  return defaultMessage;
}

/**
 * Registers a new user with Supabase Auth.
 */
export async function signUpWithEmail(
  email: string,
  password: string,
  fullName?: string,
  workspaceName?: string
): Promise<AuthResponse> {
  const supabase = getSupabaseBrowserClient();
  try {
    const emailRedirectTo =
      typeof window !== "undefined" && window.location?.origin
        ? `${window.location.origin}/login`
        : undefined;

    const { data, error } = await supabase.auth.signUp({
      email,
      password,
      options: {
        emailRedirectTo,
        data: {
          full_name: fullName ?? "",
          ...(workspaceName ? { workspace_name: workspaceName } : {}),
        },
      },
    });

    if (error) {
      const lower = error.message.toLowerCase();
      const status = (error as { status?: number }).status;
      if (
        status === 429 ||
        lower.includes("rate limit") ||
        lower.includes("too many requests") ||
        lower.includes("only request this after")
      ) {
        return {
          user: data?.user ?? null,
          session: data?.session ?? null,
          error: new Error(
            "Supabase email confirmation rate limit reached (~2–4 emails/hour on default SMTP). Please sign in with an already-verified account, wait a few minutes, or switch to Local Backend JWT for immediate testing."
          ),
        };
      }
      return {
        user: data?.user ?? null,
        session: data?.session ?? null,
        error: new Error(error.message),
      };
    }

    // When email confirmation is enabled, Supabase returns a user with an empty identities array
    // if the email is already registered. Surface a clear error instead of a false success screen.
    if (
      data?.user &&
      Array.isArray(data.user.identities) &&
      data.user.identities.length === 0
    ) {
      return {
        user: null,
        session: null,
        error: new Error("An account with this email already exists. Please sign in instead."),
      };
    }

    if (data?.session) {
      clearLocalSession();
    }

    return {
      user: data?.user ?? null,
      session: data?.session ?? null,
      error: null,
    };
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : "Network error during sign up.";
    return {
      user: null,
      session: null,
      error: new Error(message),
    };
  }
}

const LOCAL_TOKEN_KEY = "recoverysim_local_token";
const LOCAL_USER_KEY = "recoverysim_local_user";

export function getLocalToken(): string | null {
  if (typeof window === "undefined") return null;
  return sessionStorage.getItem(LOCAL_TOKEN_KEY);
}

export function setLocalSession(
  token: string,
  user: { id: string; email: string; role?: string; workspace_id?: string; full_name?: string }
): void {
  if (typeof window === "undefined") return;
  sessionStorage.setItem(LOCAL_TOKEN_KEY, token);
  sessionStorage.setItem(LOCAL_USER_KEY, JSON.stringify(user));
}

export function clearLocalSession(): void {
  if (typeof window === "undefined") return;
  sessionStorage.removeItem(LOCAL_TOKEN_KEY);
  sessionStorage.removeItem(LOCAL_USER_KEY);
}

/**
 * Signs in a user using email and password against the local FastAPI JWT auth endpoint.
 * Tab-scoped session is stored in sessionStorage for local demo isolation.
 */
export async function signInLocal(email: string, password: string): Promise<AuthResponse> {
  const baseUrl = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").replace(/\/$/, "");
  try {
    const res = await fetch(`${baseUrl}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });

    if (!res.ok) {
      let message = "Invalid email or password.";
      try {
        const errData = await res.json();
        message = extractAuthErrorMessage(errData, message);
      } catch {
        // Fall back to default message
      }
      return { user: null, session: null, error: new Error(message) };
    }

    const tokenData = await res.json();
    setLocalSession(tokenData.access_token, {
      id: tokenData.user_id,
      email,
      role: tokenData.role,
      workspace_id: tokenData.workspace_id,
    });

    const session = await getCurrentSession();
    return { user: session?.user ?? null, session, error: null };
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : "Failed to connect to local authentication service.";
    return { user: null, session: null, error: new Error(message) };
  }
}

/**
 * Registers a new user and workspace against the local FastAPI JWT auth endpoint.
 */
export async function signUpLocal(
  email: string,
  password: string,
  fullName?: string,
  workspaceName?: string
): Promise<AuthResponse> {
  const baseUrl = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").replace(/\/$/, "");
  try {
    const res = await fetch(`${baseUrl}/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email,
        password,
        full_name: fullName || "Engineer",
        workspace_name: workspaceName || (fullName ? `${fullName}'s Workspace` : "Default Workspace"),
      }),
    });

    if (!res.ok) {
      let message = "Failed to register account.";
      try {
        const errData = await res.json();
        message = extractAuthErrorMessage(errData, message);
      } catch {
        // Fall back to default message
      }
      return { user: null, session: null, error: new Error(message) };
    }

    const tokenData = await res.json();
    setLocalSession(tokenData.access_token, {
      id: tokenData.user_id,
      email,
      role: tokenData.role,
      workspace_id: tokenData.workspace_id,
      full_name: fullName,
    });

    const session = await getCurrentSession();
    return { user: session?.user ?? null, session, error: null };
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : "Failed to connect to local authentication service.";
    return { user: null, session: null, error: new Error(message) };
  }
}

/**
 * Signs out the current authenticated user and clears session tokens.
 */
export async function signOut(): Promise<{ error: Error | null }> {
  clearLocalSession();
  try {
    const supabase = getSupabaseBrowserClient();
    const { error } = await supabase.auth.signOut({ scope: "local" });
    return {
      error: error ? new Error(error.message) : null,
    };
  } catch {
    return { error: null };
  }
}

/**
 * Retrieves the current session directly from Supabase Auth without checking local session storage.
 */
export async function getSupabaseSession(): Promise<Session | null> {
  try {
    const supabase = getSupabaseBrowserClient();
    const { data } = await supabase.auth.getSession();
    return data?.session ?? null;
  } catch {
    return null;
  }
}

/**
 * Returns true if a JWT access token has a valid structure and has not expired.
 */
export function isJwtTokenUnexpired(token: string): boolean {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return false;
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), "=");
    const jsonPayload =
      typeof atob === "function"
        ? atob(padded)
        : Buffer.from(padded, "base64").toString("utf-8");
    const payload = JSON.parse(jsonPayload) as { exp?: number };
    if (typeof payload.exp === "number" && payload.exp * 1000 <= Date.now()) {
      return false;
    }
    return true;
  } catch {
    return false;
  }
}

/**
 * Retrieves the current session, checking tab-scoped local session first,
 * then falling back to Supabase Auth.
 */
export async function getCurrentSession(): Promise<Session | null> {
  if (typeof window !== "undefined") {
    const localToken = sessionStorage.getItem(LOCAL_TOKEN_KEY);
    const localUserJson = sessionStorage.getItem(LOCAL_USER_KEY);
    if (localToken && localUserJson) {
      if (!isJwtTokenUnexpired(localToken)) {
        clearLocalSession();
      } else {
        try {
          const localUser = JSON.parse(localUserJson);
          return {
            access_token: localToken,
            token_type: "bearer",
            expires_in: 3600,
            expires_at: Math.floor(Date.now() / 1000) + 3600,
            refresh_token: "",
            user: {
              id: localUser.id,
              app_metadata: { role: localUser.role || "admin" },
              user_metadata: {
                full_name: localUser.full_name || "",
                workspace_id: localUser.workspace_id,
              },
              aud: "authenticated",
              created_at: new Date().toISOString(),
              email: localUser.email,
            } as unknown as User,
          } as Session;
        } catch {
          clearLocalSession();
        }
      }
    }
  }

  return getSupabaseSession();
}

/**
 * Retrieves the raw JWT access token for attaching to backend FastAPI HTTP requests.
 */
export async function getAccessToken(): Promise<string | null> {
  const session = await getCurrentSession();
  return session?.access_token ?? null;
}

/**
 * Subscribes to authentication state changes (SIGNED_IN, SIGNED_OUT, TOKEN_REFRESHED).
 */
export function onAuthStateChange(
  callback: (event: AuthChangeEvent, session: Session | null) => void
) {
  const supabase = getSupabaseBrowserClient();
  const { data } = supabase.auth.onAuthStateChange(callback);
  return data.subscription;
}

/**
 * Forces a refresh of the current session tokens from Supabase Auth.
 */
export async function refreshSession(): Promise<Session | null> {
  if (typeof window !== "undefined" && sessionStorage.getItem(LOCAL_TOKEN_KEY)) {
    return getCurrentSession();
  }
  const supabase = getSupabaseBrowserClient();
  const { data, error } = await supabase.auth.refreshSession();
  if (error) {
    throw new Error(error.message);
  }
  return data?.session ?? null;
}
