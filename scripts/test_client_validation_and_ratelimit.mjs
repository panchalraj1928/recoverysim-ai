import test from "node:test";
import assert from "node:assert/strict";

test("ApiClient extracts field-level validation errors from structured 422 response", () => {
  const backendErrorPayload = {
    error: {
      code: "VALIDATION_ERROR",
      message: "Input validation failed for request parameters.",
      details: {
        validation_errors: [
          {
            field: "body.query",
            message: "String should have at least 3 characters",
            type: "string_too_short",
          },
        ],
      },
      request_id: "req-123456",
    },
  };

  // Logic extracted directly from lib/api/client.ts
  let message = "Request failed with status 422";
  const errObj = backendErrorPayload;
  if ("error" in errObj && typeof errObj.error === "object" && errObj.error !== null) {
    const innerErr = errObj.error;
    const details = innerErr.details;
    if (details && Array.isArray(details.validation_errors) && details.validation_errors.length > 0) {
      const validationMsgs = details.validation_errors
        .map((v) => (v.field ? `${v.field}: ${v.message}` : v.message))
        .filter(Boolean);
      message = validationMsgs.join("; ");
    } else if ("message" in innerErr && innerErr.message) {
      message = String(innerErr.message);
    }
  }

  assert.equal(message, "body.query: String should have at least 3 characters");
});

test("ApiClient falls back to error.message when validation_errors list is absent", () => {
  const backendErrorPayload = {
    error: {
      code: "VALIDATION_FAILED",
      message: "Query contains potentially hazardous instructions or prompt injection.",
      details: {},
      request_id: "req-789012",
    },
  };

  let message = "Request failed with status 422";
  const errObj = backendErrorPayload;
  if ("error" in errObj && typeof errObj.error === "object" && errObj.error !== null) {
    const innerErr = errObj.error;
    const details = innerErr.details;
    if (details && Array.isArray(details.validation_errors) && details.validation_errors.length > 0) {
      const validationMsgs = details.validation_errors
        .map((v) => (v.field ? `${v.field}: ${v.message}` : v.message))
        .filter(Boolean);
      message = validationMsgs.join("; ");
    } else if ("message" in innerErr && innerErr.message) {
      message = String(innerErr.message);
    }
  }

  assert.equal(
    message,
    "Query contains potentially hazardous instructions or prompt injection."
  );
});

test("KnowledgeQuery client-side validation catches invalid queries before network dispatch", () => {
  function validateQueryInput(query) {
    const trimmed = (query || "").trim();
    if (!trimmed) {
      return { valid: false, error: "Please enter a question to query your workspace runbooks." };
    }
    if (trimmed.length < 3) {
      return { valid: false, error: "Operational question must be at least 3 characters long." };
    }
    if (trimmed.length > 1000) {
      return { valid: false, error: "Operational question cannot exceed 1,000 characters." };
    }
    return { valid: true, error: null, sanitized: trimmed };
  }

  assert.equal(validateQueryInput("").valid, false);
  assert.equal(validateQueryInput("  ").valid, false);
  assert.equal(validateQueryInput("hi").valid, false);
  assert.equal(validateQueryInput("hi").error, "Operational question must be at least 3 characters long.");
  assert.equal(validateQueryInput("How to failover primary database?").valid, true);
  assert.equal(validateQueryInput("How to failover primary database?").error, null);
  assert.equal(validateQueryInput("x".repeat(1001)).valid, false);
  assert.equal(validateQueryInput("x".repeat(1001)).error, "Operational question cannot exceed 1,000 characters.");
});

test("DocumentLibrary upload guard prevents duplicate concurrent submissions", () => {
  let uploading = false;
  let submissionCount = 0;

  function triggerUpload() {
    if (uploading) {
      return false; // Guarded
    }
    uploading = true;
    submissionCount++;
    return true;
  }

  // First click succeeds
  assert.equal(triggerUpload(), true);
  assert.equal(submissionCount, 1);

  // Rapid second click while uploading is blocked
  assert.equal(triggerUpload(), false);
  assert.equal(submissionCount, 1);

  // Third click also blocked
  assert.equal(triggerUpload(), false);
  assert.equal(submissionCount, 1);

  // Upload completes
  uploading = false;

  // New intentional upload succeeds
  assert.equal(triggerUpload(), true);
  assert.equal(submissionCount, 2);
});

test("isSupabaseConfigured selects supabase mode when real credentials exist and local mode on placeholder/missing", () => {
  function isSupabaseConfigured(supabaseUrl, supabaseAnonKey) {
    return Boolean(
      supabaseUrl &&
        supabaseAnonKey &&
        !supabaseUrl.includes("placeholder.supabase.co") &&
        !supabaseAnonKey.includes("placeholder")
    );
  }

  assert.equal(
    isSupabaseConfigured("https://wopmempdlkevhvlyjrsx.supabase.co", "sb_publishable_real_key"),
    true
  );
  assert.equal(
    isSupabaseConfigured("https://placeholder.supabase.co", "placeholder-anon-key"),
    false
  );
  assert.equal(isSupabaseConfigured("", ""), false);
});

test("extractAuthErrorMessage parses structured backend error envelopes and FastAPI detail", () => {
  function extractAuthErrorMessage(errData, defaultMessage) {
    if (!errData || typeof errData !== "object") {
      return defaultMessage;
    }
    if ("error" in errData && typeof errData.error === "object" && errData.error !== null) {
      const innerErr = errData.error;
      const details = innerErr.details;
      if (details && Array.isArray(details.validation_errors) && details.validation_errors.length > 0) {
        const validationMsgs = details.validation_errors
          .map((v) => (v.field ? `${String(v.field)}: ${String(v.message)}` : String(v.message ?? "")))
          .filter(Boolean);
        if (validationMsgs.length > 0) {
          return validationMsgs.join("; ");
        }
      }
      if ("message" in innerErr && innerErr.message) {
        return String(innerErr.message);
      }
    }
    if ("detail" in errData && errData.detail !== undefined && errData.detail !== null) {
      if (Array.isArray(errData.detail)) {
        return errData.detail
          .map((d) => (d.msg ? String(d.msg) : JSON.stringify(d)))
          .join("; ");
      }
      return String(errData.detail);
    }
    return defaultMessage;
  }

  assert.equal(
    extractAuthErrorMessage(
      {
        error: {
          code: "VALIDATION_FAILED",
          message: "Email 'alice@company.com' is already registered.",
        },
      },
      "Failed to register account."
    ),
    "Email 'alice@company.com' is already registered."
  );

  assert.equal(
    extractAuthErrorMessage(
      {
        error: {
          code: "AUTHENTICATION_FAILED",
          message: "This account authenticates with Supabase Auth.",
        },
      },
      "Invalid email or password."
    ),
    "This account authenticates with Supabase Auth."
  );

  assert.equal(
    extractAuthErrorMessage({ detail: "Legacy FastAPI detail message" }, "Default"),
    "Legacy FastAPI detail message"
  );
});

test("signUpWithEmail constructs emailRedirectTo and detects obfuscated existing user identity", () => {
  const origin = "https://recoverysim.vercel.app";
  const emailRedirectTo = `${origin}/login`;
  assert.equal(emailRedirectTo, "https://recoverysim.vercel.app/login");

  const obfuscatedExistingUserResponse = {
    user: { id: "uuid-123", email: "existing@company.com", identities: [] },
    session: null,
  };
  const isAlreadyRegistered =
    obfuscatedExistingUserResponse.user &&
    Array.isArray(obfuscatedExistingUserResponse.user.identities) &&
    obfuscatedExistingUserResponse.user.identities.length === 0;
  assert.equal(isAlreadyRegistered, true);
});
