import test from "node:test";
import assert from "node:assert/strict";

// Mock the browser environment (window and sessionStorage)
class MockSessionStorage {
  constructor() {
    this.store = new Map();
  }
  getItem(key) {
    return this.store.get(key) ?? null;
  }
  setItem(key, value) {
    this.store.set(key, String(value));
  }
  removeItem(key) {
    this.store.delete(key);
  }
  clear() {
    this.store.clear();
  }
}

globalThis.window = {};
globalThis.sessionStorage = new MockSessionStorage();

// Test the session management constants and functions logic
const LOCAL_TOKEN_KEY = "recoverysim_local_token";
const LOCAL_USER_KEY = "recoverysim_local_user";

function setLocalSession(token, user) {
  sessionStorage.setItem(LOCAL_TOKEN_KEY, token);
  sessionStorage.setItem(LOCAL_USER_KEY, JSON.stringify(user));
}

function clearLocalSession() {
  sessionStorage.removeItem(LOCAL_TOKEN_KEY);
  sessionStorage.removeItem(LOCAL_USER_KEY);
}

function getCurrentSessionMock(supabaseSession) {
  const localToken = sessionStorage.getItem(LOCAL_TOKEN_KEY);
  const localUserJson = sessionStorage.getItem(LOCAL_USER_KEY);
  if (localToken && localUserJson) {
    try {
      const localUser = JSON.parse(localUserJson);
      return {
        access_token: localToken,
        token_type: "bearer",
        user: { id: localUser.id, email: localUser.email },
      };
    } catch {
      clearLocalSession();
    }
  }
  return supabaseSession;
}

test("Session Precedence: Local token in sessionStorage takes precedence if not cleared", () => {
  sessionStorage.clear();
  const mockSupabaseSession = { access_token: "supabase-cloud-jwt", user: { id: "supa-1" } };
  
  setLocalSession("local-jwt-token", { id: "local-user-1", email: "local@test.com" });
  assert.equal(sessionStorage.getItem(LOCAL_TOKEN_KEY), "local-jwt-token");

  const session = getCurrentSessionMock(mockSupabaseSession);
  assert.equal(session.access_token, "local-jwt-token");
});

test("Session Precedence: Switching to Supabase clears local session without deleting Supabase credentials", () => {
  sessionStorage.clear();
  const mockSupabaseSession = { access_token: "supabase-cloud-jwt", user: { id: "supa-1" } };
  
  // Stale local token exists
  setLocalSession("stale-local-jwt", { id: "old-user", email: "old@test.com" });
  assert.equal(sessionStorage.getItem(LOCAL_TOKEN_KEY), "stale-local-jwt");

  // User authenticates with Supabase or switches to Supabase mode
  clearLocalSession();
  assert.equal(sessionStorage.getItem(LOCAL_TOKEN_KEY), null);
  assert.equal(sessionStorage.getItem(LOCAL_USER_KEY), null);

  // Now getCurrentSession resolves the authentic Supabase session
  const session = getCurrentSessionMock(mockSupabaseSession);
  assert.equal(session.access_token, "supabase-cloud-jwt");
  assert.equal(session.user.id, "supa-1");
});

test("Session Precedence: Corrupted JSON in local storage fails gracefully and clears token", () => {
  sessionStorage.clear();
  const mockSupabaseSession = { access_token: "supabase-cloud-jwt", user: { id: "supa-1" } };
  
  sessionStorage.setItem(LOCAL_TOKEN_KEY, "some-token");
  sessionStorage.setItem(LOCAL_USER_KEY, "INVALID_JSON_OBJECT");

  const session = getCurrentSessionMock(mockSupabaseSession);
  assert.equal(session.access_token, "supabase-cloud-jwt");
  assert.equal(session.user.id, "supa-1");
  assert.equal(sessionStorage.getItem(LOCAL_TOKEN_KEY), null);
});

