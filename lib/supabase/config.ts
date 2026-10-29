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
