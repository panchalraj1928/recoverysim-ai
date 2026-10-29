import { createClient, SupabaseClient } from "@supabase/supabase-js";
import { getSupabasePublicConfig } from "./config";

let browserClient: SupabaseClient | null = null;
let isPlaceholder = false;
let loggedDiagnostic = false;

function getSafeHostname(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return url ? "(invalid-url)" : "(empty)";
  }
}

/**
 * Safe diagnostic that logs only the Supabase hostname and configuration status.
 * NEVER prints credentials, anon keys, or tokens.
 */
function logSupabaseDiagnostics(supabaseUrl: string, supabaseAnonKey: string, isDummy: boolean) {
  if (typeof window === "undefined" || loggedDiagnostic) return;
  loggedDiagnostic = true;

  const hostname = getSafeHostname(supabaseUrl);
  const isUrlMissing = !supabaseUrl;
  const isKeyMissing = !supabaseAnonKey;
  const isUrlPlaceholder = supabaseUrl.includes("placeholder.supabase.co");
  const isKeyPlaceholder = supabaseAnonKey.includes("placeholder");

  if (isDummy || isUrlMissing || isKeyMissing || isUrlPlaceholder || isKeyPlaceholder) {
    console.warn("[RecoverySim Auth Diagnostic]", {
      status: "CONFIG_INCOMPLETE",
      supabaseHost: hostname,
      urlMissing: isUrlMissing,
      keyMissing: isKeyMissing,
      isPlaceholder: isUrlPlaceholder || isKeyPlaceholder || isDummy,
      note: "NEXT_PUBLIC_SUPABASE_URL or NEXT_PUBLIC_SUPABASE_ANON_KEY missing or placeholder in .env.local. A Next.js dev server restart is required after updating .env.local.",
    });
  } else {
    console.info("[RecoverySim Auth Diagnostic]", {
      status: "CONFIG_ACTIVE",
      supabaseHost: hostname,
      urlConfigured: true,
      keyConfigured: true,
      isPlaceholder: false,
    });
  }
}

/**
 * Returns a singleton instance of the browser Supabase client.
 *
 * CRITICAL SECURITY ARCHITECTURE:
 * This client strictly uses publishable credentials (NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY).
 * Never import or reference service-role keys, database passwords, or backend secrets here.
 */
export function getSupabaseBrowserClient(): SupabaseClient {
  const { supabaseUrl, supabaseAnonKey } = getSupabasePublicConfig();

  // If already instantiated with valid, non-placeholder credentials, return singleton
  if (browserClient && !isPlaceholder && supabaseUrl && supabaseAnonKey && !supabaseUrl.includes("placeholder")) {
    return browserClient;
  }

  // If credentials missing or placeholder, create dummy client and warn
  if (!supabaseUrl || !supabaseAnonKey || supabaseUrl.includes("placeholder.supabase.co")) {
    isPlaceholder = true;
    logSupabaseDiagnostics(supabaseUrl, supabaseAnonKey, true);
    browserClient = createClient(
      supabaseUrl || "https://placeholder.supabase.co",
      supabaseAnonKey || "placeholder-anon-key",
      {
        auth: {
          persistSession: typeof window !== "undefined",
          autoRefreshToken: typeof window !== "undefined",
          detectSessionInUrl: typeof window !== "undefined",
        },
      }
    );
    return browserClient;
  }

  // Valid credentials found: initialize and cache real client
  isPlaceholder = false;
  logSupabaseDiagnostics(supabaseUrl, supabaseAnonKey, false);
  browserClient = createClient(supabaseUrl, supabaseAnonKey, {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
      detectSessionInUrl: true,
    },
  });

  return browserClient;
}
