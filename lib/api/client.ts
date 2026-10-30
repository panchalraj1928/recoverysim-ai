import { getAccessToken } from "../supabase/auth";
import { resolveApiBaseUrl } from "../supabase/config";

export { resolveApiBaseUrl };

export class ApiError extends Error {
  constructor(
    public status: number,
    public message: string,
    public data?: unknown
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/**
 * Unified API Client for communicating with the RecoverySim AI FastAPI backend on Render.
 * Automatically injects verified Supabase JWT bearer tokens into requests.
 */
class ApiClient {
  private baseUrl: string;

  constructor() {
    this.baseUrl = resolveApiBaseUrl();
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> {
    const token = await getAccessToken();
    const cleanEndpoint = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;
    const url = `${this.baseUrl}${cleanEndpoint}`;

    const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;

    const headers: Record<string, string> = {
      ...(isFormData ? {} : { "Content-Type": "application/json" }),
      ...(options.headers as Record<string, string>),
    };

    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    const response = await fetch(url, {
      ...options,
      headers,
    });

    if (!response.ok) {
      let errorData: unknown;
      try {
        errorData = await response.json();
      } catch {
        errorData = await response.text();
      }
      let message = response.statusText || `Request failed with status ${response.status}`;
      if (typeof errorData === "object" && errorData !== null) {
        const errObj = errorData as Record<string, unknown>;
        if ("detail" in errObj && errObj.detail) {
          if (Array.isArray(errObj.detail)) {
            message = errObj.detail
              .map((d: Record<string, unknown>) => (typeof d === "object" && d !== null && "msg" in d ? String(d.msg) : JSON.stringify(d)))
              .join("; ");
          } else {
            message = String(errObj.detail);
          }
        } else if (
          "error" in errObj &&
          typeof errObj.error === "object" &&
          errObj.error !== null
        ) {
          const innerErr = errObj.error as Record<string, unknown>;
          const details = innerErr.details as Record<string, unknown> | undefined;
          if (details && Array.isArray(details.validation_errors) && details.validation_errors.length > 0) {
            const validationMsgs = (details.validation_errors as Array<{ field?: string; message?: string }>)
              .map((v) => (v.field ? `${v.field}: ${v.message}` : v.message))
              .filter(Boolean);
            message = validationMsgs.join("; ");
          } else if ("message" in innerErr && innerErr.message) {
            message = String(innerErr.message);
          }
        }
      }

      throw new ApiError(response.status, message, errorData);
    }

    if (response.status === 204) {
      return null as T;
    }

    return response.json() as Promise<T>;
  }

  public get<T>(endpoint: string, options?: RequestInit): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: "GET" });
  }

  public post<T>(endpoint: string, body?: unknown, options?: RequestInit): Promise<T> {
    return this.request<T>(endpoint, {
      ...options,
      method: "POST",
      body: body ? JSON.stringify(body) : undefined,
    });
  }

  public postForm<T>(endpoint: string, formData: FormData, options?: RequestInit): Promise<T> {
    return this.request<T>(endpoint, {
      ...options,
      method: "POST",
      body: formData,
    });
  }

  public patch<T>(endpoint: string, body?: unknown, options?: RequestInit): Promise<T> {
    return this.request<T>(endpoint, {
      ...options,
      method: "PATCH",
      body: body ? JSON.stringify(body) : undefined,
    });
  }

  public delete<T>(endpoint: string, options?: RequestInit): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: "DELETE" });
  }
}

export const apiClient = new ApiClient();
