/**
 * Supabase Frontend Client Configuration
 *
 * CRITICAL SECURITY ARCHITECTURE:
 * In Next.js, only environment variables prefixed with NEXT_PUBLIC_ are bundled into client-side code.
 * - NEXT_PUBLIC_SUPABASE_URL: Safe for browser exposure (public endpoint)
 * - NEXT_PUBLIC_SUPABASE_ANON_KEY: Safe for browser exposure (authenticated via PostgreSQL RLS)
 *
 * NEVER import, configure, or expose:
 * - SUPABASE_SERVICE_ROLE_KEY (Bypasses all RLS - server-side only!)
 * - SUPABASE_JWT_SECRET (Used only on backend to verify tokens)
 * - DATABASE_URL (Direct database connection credentials)
 */

export interface SupabasePublicConfig {
  supabaseUrl: string;
  supabaseAnonKey: string;
}

export function getSupabasePublicConfig(): SupabasePublicConfig {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "";
  const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "";

  return {
    supabaseUrl,
    supabaseAnonKey,
  };
}

/**
 * Returns true when real (non-placeholder) public Supabase credentials are configured.
 */
export function isSupabaseConfigured(): boolean {
  const { supabaseUrl, supabaseAnonKey } = getSupabasePublicConfig();
  return Boolean(
    supabaseUrl &&
      supabaseAnonKey &&
      !supabaseUrl.includes("placeholder.supabase.co") &&
      !supabaseAnonKey.includes("placeholder")
  );
}

const DEFAULT_LOCAL_API_URL = "http://localhost:8000/api/v1";

/**
 * Resolves and normalizes NEXT_PUBLIC_API_URL for the dedicated FastAPI backend (Render in production,
 * localhost:8000 in development). Rejects invalid relative '/api/v1' paths when the backend is hosted
 * separately and ensures '/api/v1' is appended when an origin-only URL is provided.
 */
export function resolveApiBaseUrl(rawUrl?: string): string {
  const configured = (rawUrl ?? process.env.NEXT_PUBLIC_API_URL ?? "").trim().replace(/\/+$/, "");

  if (!configured) {
    return DEFAULT_LOCAL_API_URL;
  }

  if (configured.startsWith("/")) {
    if (typeof window !== "undefined") {
      console.error(
        "[RecoverySim API Config] Relative NEXT_PUBLIC_API_URL ('%s') is unsupported because the FastAPI backend is hosted separately on Render. Configure NEXT_PUBLIC_API_URL=https://<your-render-service>.onrender.com/api/v1 in Vercel.",
        configured
      );
    }
    return DEFAULT_LOCAL_API_URL;
  }

  try {
    const parsed = new URL(configured);
    const pathname = parsed.pathname.replace(/\/+$/, "");
    if (!pathname || pathname === "") {
      parsed.pathname = "/api/v1";
    } else if (pathname === "/api") {
      parsed.pathname = "/api/v1";
    } else {
      parsed.pathname = pathname;
    }
    return parsed.toString().replace(/\/+$/, "");
  } catch {
    return configured.endsWith("/api/v1") ? configured : `${configured}/api/v1`;
  }
}
