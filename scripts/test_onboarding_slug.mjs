import test from "node:test";
import assert from "node:assert/strict";

// Helper functions mirroring app/onboarding/page.tsx logic
function generateSlug(name) {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/(^-|-$)/g, "");
}

function sanitizeManualSlug(rawSlug) {
  return rawSlug.toLowerCase().replace(/[^a-z0-9-]/g, "");
}

function prepareOnboardingPayload(workspaceName, workspaceSlug) {
  const trimmedName = workspaceName.trim();
  if (!trimmedName || trimmedName.length < 2) {
    return { error: "Workspace name must be at least 2 characters." };
  }

  const trimmedSlug = workspaceSlug.trim().toLowerCase().replace(/(^-|-$)/g, "");
  if (trimmedSlug && trimmedSlug.length < 2) {
    return { error: "Workspace identifier must be at least 2 characters." };
  }

  const payload = { workspace_name: trimmedName };
  if (trimmedSlug) {
    payload.workspace_slug = trimmedSlug;
  }
  return { payload };
}

// Simulated React Component State
class OnboardingState {
  constructor() {
    this.workspaceName = "";
    this.workspaceSlug = "";
    this.slugManuallyEdited = false;
  }

  onWorkspaceNameChange(newName) {
    this.workspaceName = newName;
    if (!this.slugManuallyEdited) {
      this.workspaceSlug = generateSlug(newName);
    }
  }

  onWorkspaceSlugChange(rawSlug) {
    const val = sanitizeManualSlug(rawSlug);
    this.workspaceSlug = val;
    this.slugManuallyEdited = val.length > 0;
  }
}

test("Continuous dynamic slug generation during keystroke typing", () => {
  const state = new OnboardingState();

  state.onWorkspaceNameChange("A");
  assert.equal(state.workspaceSlug, "a");

  // In the old buggy implementation, !workspaceSlug evaluated to false here
  // and the slug remained frozen at 'a'.
  state.onWorkspaceNameChange("Ac");
  assert.equal(state.workspaceSlug, "ac");

  state.onWorkspaceNameChange("Acme");
  assert.equal(state.workspaceSlug, "acme");

  state.onWorkspaceNameChange("Acme Corp");
  assert.equal(state.workspaceSlug, "acme-corp");

  state.onWorkspaceNameChange("Acme Corp Platform");
  assert.equal(state.workspaceSlug, "acme-corp-platform");
});

test("Manual slug editing stops auto-generation overwrite", () => {
  const state = new OnboardingState();

  state.onWorkspaceNameChange("Acme Corp");
  assert.equal(state.workspaceSlug, "acme-corp");

  // User manually edits the slug
  state.onWorkspaceSlugChange("custom-org-id");
  assert.equal(state.workspaceSlug, "custom-org-id");
  assert.equal(state.slugManuallyEdited, true);

  // Subsequent workspace name edits do NOT overwrite the custom slug
  state.onWorkspaceNameChange("Acme Corp Enterprise");
  assert.equal(state.workspaceSlug, "custom-org-id");
});

test("Clearing custom slug re-enables auto-generation", () => {
  const state = new OnboardingState();

  state.onWorkspaceNameChange("Acme");
  state.onWorkspaceSlugChange("custom-id");
  assert.equal(state.workspaceSlug, "custom-id");

  // User clears slug
  state.onWorkspaceSlugChange("");
  assert.equal(state.workspaceSlug, "");
  assert.equal(state.slugManuallyEdited, false);

  // Subsequent typing in workspace name resumes auto-generation
  state.onWorkspaceNameChange("Acme Global");
  assert.equal(state.workspaceSlug, "acme-global");
});

test("Payload preparation rejects 1-character workspace name with friendly error", () => {
  const result = prepareOnboardingPayload("A", "a");
  assert.equal(result.payload, undefined);
  assert.equal(result.error, "Workspace name must be at least 2 characters.");
});

test("Payload preparation rejects 1-character manual slug before API call", () => {
  const result = prepareOnboardingPayload("Acme Corp", "x");
  assert.equal(result.payload, undefined);
  assert.equal(result.error, "Workspace identifier must be at least 2 characters.");
});

test("Payload preparation omits empty slug so backend can safely derive it", () => {
  const result = prepareOnboardingPayload("Acme Corp", "");
  assert.equal(result.error, undefined);
  assert.deepEqual(result.payload, { workspace_name: "Acme Corp" });
});

test("Payload preparation includes valid slug with trimming and sanitization", () => {
  const result = prepareOnboardingPayload("  Acme Corp  ", "  acme-corp-custom  ");
  assert.equal(result.error, undefined);
  assert.deepEqual(result.payload, {
    workspace_name: "Acme Corp",
    workspace_slug: "acme-corp-custom",
  });
});

