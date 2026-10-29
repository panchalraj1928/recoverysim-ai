"use client";

import { useEffect, useState, useRef, useCallback } from "react";
import { apiClient, ApiError } from "@/lib/api/client";

export interface DocumentItem {
  id: string;
  workspace_id: string;
  title: string;
  filename: string;
  file_type: string;
  file_size_bytes: number;
  checksum_sha256: string;
  status: string;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

interface DocumentLibraryProps {
  onDocumentCountChange?: (count: number) => void;
}

export default function DocumentLibrary({ onDocumentCountChange }: DocumentLibraryProps) {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Upload state
  const [title, setTitle] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const countCallbackRef = useRef(onDocumentCountChange);

  useEffect(() => {
    countCallbackRef.current = onDocumentCountChange;
  }, [onDocumentCountChange]);

  const fetchDocuments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiClient.get<DocumentItem[]>("/documents/");
      setDocuments(data || []);
      if (countCallbackRef.current) {
        countCallbackRef.current(data ? data.length : 0);
      }
    } catch (err: unknown) {
      const msg = err instanceof ApiError ? err.message : "Failed to load workspace documents.";
      setError(msg);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function init() {
      try {
        const data = await apiClient.get<DocumentItem[]>("/documents/");
        if (!active) return;
        setDocuments(data || []);
        if (countCallbackRef.current) {
          countCallbackRef.current(data ? data.length : 0);
        }
      } catch (err: unknown) {
        if (!active) return;
        const msg = err instanceof ApiError ? err.message : "Failed to load workspace documents.";
        setError(msg);
      } finally {
        if (active) setLoading(false);
      }
    }
    init();
    return () => {
      active = false;
    };
  }, []);

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    setUploadError(null);
    setUploadSuccess(null);
    if (e.target.files && e.target.files.length > 0) {
      const file = e.target.files[0];
      setSelectedFile(file);
      // Auto-suggest title from filename if title is empty
      if (!title) {
        const cleanName = file.name.replace(/\.[^/.]+$/, "").replace(/[-_]/g, " ");
        setTitle(cleanName.charAt(0).toUpperCase() + cleanName.slice(1));
      }
    }
  }

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (uploading) return; // Prevent duplicate concurrent uploads

    setUploadError(null);
    setUploadSuccess(null);

    if (!selectedFile) {
      setUploadError("Please select a document file (.pdf, .md, .txt) to upload.");
      return;
    }

    if (!title.trim()) {
      setUploadError("Please provide an operational title for this document.");
      return;
    }

    setUploading(true);
    setUploadProgress("Uploading file & indexing vector embeddings...");

    try {
      const formData = new FormData();
      formData.append("file", selectedFile);
      formData.append("title", title.trim());

      const newDoc = await apiClient.postForm<DocumentItem>("/documents/upload", formData);

      setUploadSuccess(`Document "${newDoc.title}" indexed successfully with ${newDoc.chunk_count} vector chunks.`);
      setTitle("");
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }

      // Refresh document list
      await fetchDocuments();
    } catch (err: unknown) {
      let msg = "Failed to upload and index document.";
      if (err instanceof ApiError) {
        if (err.status === 429) {
          msg = err.message || "Upload rate limit reached (429). Please wait before uploading another document.";
        } else if (err.status === 502) {
          msg = err.message || "Upstream AI provider error (502). Please verify your AI provider credentials or quota.";
        } else {
          msg = err.message;
        }
      } else if (err instanceof Error) {
        msg = err.message;
      }
      setUploadError(msg);
      // Refresh document list so any created/failed document record is displayed
      await fetchDocuments();
    } finally {
      setUploading(false);
      setUploadProgress(null);
    }
  }

  async function handleDelete(docId: string, docTitle: string) {
    if (!confirm(`Are you sure you want to delete "${docTitle}" and all associated vector embeddings?`)) {
      return;
    }

    setDeletingId(docId);
    try {
      await apiClient.delete(`/documents/${docId}`);
      setDocuments((prev) => prev.filter((d) => d.id !== docId));
      if (onDocumentCountChange) {
        onDocumentCountChange(documents.length - 1);
      }
    } catch (err: unknown) {
      alert(err instanceof ApiError ? err.message : "Failed to delete document.");
    } finally {
      setDeletingId(null);
    }
  }

  function formatBytes(bytes: number): string {
    if (bytes === 0) return "0 B";
    const k = 1024;
    const sizes = ["B", "KB", "MB", "GB"];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return `${parseFloat((bytes / Math.pow(k, i)).toFixed(1))} ${sizes[i]}`;
  }

  function formatDate(isoString: string): string {
    try {
      const d = new Date(isoString);
      return d.toLocaleDateString(undefined, {
        month: "short",
        day: "numeric",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return isoString;
    }
  }

  return (
    <div className="space-y-6" id="document-library-section">
      {/* Upload Card */}
      <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-6 backdrop-blur-xl">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-5 border-b border-zinc-800/80">
          <div>
            <h2 className="text-lg font-bold text-white flex items-center gap-2">
              <svg className="w-5 h-5 text-indigo-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"
                />
              </svg>
              Upload Operational Runbook
            </h2>
            <p className="text-xs text-zinc-400 mt-1">
              Upload disaster recovery runbooks (PDF, Markdown) to index into your isolated workspace vector store.
            </p>
          </div>
          <span className="self-start sm:self-auto px-2.5 py-1 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
            pgvector (1536-dim)
          </span>
        </div>

        {uploadError && (
          <div
            id="document-upload-error"
            role="alert"
            className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-300 flex items-start gap-3"
          >
            <svg className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <div className="flex-1">
              <span className="font-semibold">Upload failed:</span> {uploadError}
            </div>
            <button onClick={() => setUploadError(null)} className="text-rose-400 hover:text-rose-200">
              Dismiss
            </button>
          </div>
        )}

        {uploadSuccess && (
          <div
            id="document-upload-success"
            role="status"
            className="mt-4 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-xs text-emerald-300 flex items-start gap-3"
          >
            <svg className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M5 13l4 4L19 7" />
            </svg>
            <div className="flex-1 font-medium">{uploadSuccess}</div>
            <button onClick={() => setUploadSuccess(null)} className="text-emerald-400 hover:text-emerald-200">
              Dismiss
            </button>
          </div>
        )}

        <form onSubmit={handleUpload} className="mt-5 grid grid-cols-1 md:grid-cols-12 gap-4 items-end">
          <div className="md:col-span-5">
            <label htmlFor="document-title-input" className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-1.5">
              Document Title
            </label>
            <input
              id="document-title-input"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Primary DB Failover Procedure"
              disabled={uploading}
              required
              className="w-full rounded-xl border border-zinc-700/80 bg-zinc-800/50 px-3.5 py-2.5 text-sm text-white placeholder-zinc-500 focus:border-indigo-500 focus:bg-zinc-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-50"
            />
          </div>

          <div className="md:col-span-4">
            <label htmlFor="document-file-input" className="block text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-1.5">
              PDF or Markdown File
            </label>
            <input
              id="document-file-input"
              ref={fileInputRef}
              type="file"
              accept=".pdf,.md,.markdown,.txt"
              onChange={handleFileChange}
              disabled={uploading}
              required
              className="w-full text-xs text-zinc-400 file:mr-3 file:py-2 file:px-3 file:rounded-lg file:border-0 file:text-xs file:font-semibold file:bg-zinc-800 file:text-indigo-400 hover:file:bg-zinc-700 cursor-pointer disabled:opacity-50"
            />
          </div>

          <div className="md:col-span-3">
            <button
              id="document-upload-btn"
              type="submit"
              disabled={uploading || !selectedFile}
              className="w-full rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white shadow-lg shadow-indigo-600/30 hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/40 disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 transition-all"
            >
              {uploading ? (
                <>
                  <div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>Indexing...</span>
                </>
              ) : (
                <>
                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
                  </svg>
                  <span>Upload & Index</span>
                </>
              )}
            </button>
          </div>
        </form>

        {uploadProgress && (
          <div className="mt-3 flex items-center gap-2 text-xs text-indigo-400 animate-pulse">
            <div className="w-2 h-2 rounded-full bg-indigo-500 animate-ping" />
            <span>{uploadProgress}</span>
          </div>
        )}
      </div>

      {/* Document Library Table Card */}
      <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 backdrop-blur-xl overflow-hidden">
        <div className="p-6 border-b border-zinc-800/80 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <h2 className="text-base font-bold text-white flex items-center gap-2">
              <svg className="w-5 h-5 text-indigo-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253"
                />
              </svg>
              Workspace Document Library
            </h2>
            <span className="px-2 py-0.5 rounded text-xs font-semibold bg-zinc-800 text-zinc-300">
              {documents.length} {documents.length === 1 ? "document" : "documents"}
            </span>
          </div>

          <button
            id="document-refresh-btn"
            onClick={fetchDocuments}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-zinc-700 bg-zinc-800/80 text-xs font-medium text-zinc-200 hover:bg-zinc-700 transition-colors disabled:opacity-50"
          >
            {loading ? (
              <div className="w-3 h-3 border-2 border-zinc-300 border-t-transparent rounded-full animate-spin" />
            ) : (
              <svg className="w-3.5 h-3.5 text-zinc-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
                />
              </svg>
            )}
            <span>Reload</span>
          </button>
        </div>

        {error && (
          <div id="document-library-error" className="p-6 text-center">
            <p className="text-sm text-rose-400">{error}</p>
            <button
              id="document-retry-btn"
              onClick={fetchDocuments}
              className="mt-3 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-medium text-zinc-200"
            >
              Retry
            </button>
          </div>
        )}

        {loading ? (
          <div className="p-12 flex flex-col items-center justify-center gap-3">
            <div className="w-6 h-6 border-2 border-indigo-500 border-t-transparent rounded-full animate-spin" />
            <p className="text-xs text-zinc-400">Loading indexed documents...</p>
          </div>
        ) : documents.length === 0 ? (
          <div id="document-empty-state" className="p-12 text-center">
            <div className="mx-auto w-12 h-12 rounded-xl bg-zinc-800/60 border border-zinc-700/60 flex items-center justify-center text-zinc-500 mb-3">
              <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M9 13h6m-3-3v6m5 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
                />
              </svg>
            </div>
            <h3 className="text-sm font-semibold text-white">No documents uploaded yet</h3>
            <p className="text-xs text-zinc-400 mt-1 max-w-sm mx-auto">
              Upload PDF or Markdown runbooks above. They will be partitioned into overlapping text chunks, embedded, and indexed for disaster recovery Q&A.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs" id="document-library-table">
              <thead className="bg-zinc-800/40 border-b border-zinc-800 text-zinc-400 font-semibold uppercase tracking-wider">
                <tr>
                  <th className="py-3 px-4">Title & Filename</th>
                  <th className="py-3 px-4">Type</th>
                  <th className="py-3 px-4">Size</th>
                  <th className="py-3 px-4">Vector Chunks</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Indexed Date</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-800/60 text-zinc-300">
                {documents.map((doc, idx) => (
                  <tr key={doc.id} id={`document-row-${idx}`} className="hover:bg-zinc-800/20 transition-colors">
                    <td className="py-3.5 px-4 font-medium text-white">
                      <div className="font-semibold text-zinc-100">{doc.title}</div>
                      <div className="text-[11px] text-zinc-400 font-mono mt-0.5">{doc.filename}</div>
                    </td>
                    <td className="py-3.5 px-4">
                      <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wide bg-zinc-800 text-zinc-300 border border-zinc-700/60">
                        {doc.file_type.replace(/^\./, "")}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 text-zinc-400 font-mono">{formatBytes(doc.file_size_bytes)}</td>
                    <td className="py-3.5 px-4">
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                        <span className="w-1.5 h-1.5 rounded-full bg-indigo-400" />
                        {doc.chunk_count} {doc.chunk_count === 1 ? "chunk" : "chunks"}
                      </span>
                    </td>
                    <td className="py-3.5 px-4">
                      {doc.status === "indexed" ? (
                        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                          Indexed
                        </span>
                      ) : doc.status === "failed" ? (
                        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-rose-500/10 text-rose-400 border border-rose-500/20">
                          <span className="w-1.5 h-1.5 rounded-full bg-rose-400" />
                          Failed
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20">
                          <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" />
                          {doc.status}
                        </span>
                      )}
                    </td>
                    <td className="py-3.5 px-4 text-zinc-400">{formatDate(doc.created_at)}</td>
                    <td className="py-3.5 px-4 text-right">
                      <button
                        id={`document-delete-btn-${idx}`}
                        onClick={() => handleDelete(doc.id, doc.title)}
                        disabled={deletingId === doc.id}
                        className="px-2.5 py-1 rounded bg-rose-500/10 text-rose-400 hover:bg-rose-500/20 border border-rose-500/20 transition-colors disabled:opacity-50 text-[11px] font-medium"
                      >
                        {deletingId === doc.id ? "Deleting..." : "Delete"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
