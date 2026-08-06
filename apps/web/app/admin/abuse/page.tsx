"use client";

import { useEffect, useState } from "react";
import {
  AbuseCase,
  AbuseCaseStatus,
  AbuseCaseType,
  ApiError,
  InstitutionDomain,
  addInstitutionDomain,
  allowAbuseCase,
  blockAbuseCase,
  deleteInstitutionDomain,
  getAbuseCase,
  listAbuseCases,
  listInstitutionDomains,
} from "@/lib/api-client";

const PAGE_SIZE = 20;

const TYPE_OPTIONS: { value: AbuseCaseType | ""; label: string }[] = [
  { value: "", label: "All types" },
  { value: "duplicate_face", label: "Duplicate face" },
  { value: "session_anomaly", label: "Session anomaly" },
  { value: "liveness_review", label: "Liveness review" },
];

const STATUS_OPTIONS: { value: AbuseCaseStatus | ""; label: string }[] = [
  { value: "", label: "All statuses" },
  { value: "open", label: "Open" },
  { value: "blocked", label: "Blocked" },
  { value: "allowed", label: "Allowed" },
];

const STATUS_STYLES: Record<AbuseCaseStatus, string> = {
  open: "bg-amber-100 text-amber-700",
  blocked: "bg-red-100 text-red-700",
  allowed: "bg-green-100 text-green-700",
};

function StatusBadge({ status }: { status: AbuseCaseStatus }) {
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[status]}`}>
      {status}
    </span>
  );
}

function CaseDetail({
  abuseCase,
  onResolved,
}: {
  abuseCase: AbuseCase;
  onResolved: (updated: AbuseCase) => void;
}) {
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleAction(action: "block" | "allow") {
    setSaving(true);
    setError(null);
    try {
      const updated =
        action === "block"
          ? await blockAbuseCase(abuseCase.id, note)
          : await allowAbuseCase(abuseCase.id, note);
      setNote("");
      onResolved(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded-md border border-gray-200 p-4 flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-medium">Case {abuseCase.id.slice(0, 8)}</h2>
        <StatusBadge status={abuseCase.status} />
      </div>
      <p className="text-sm text-gray-600">
        {abuseCase.type.replace(/_/g, " ")} · user {abuseCase.user_id.slice(0, 8)} · opened{" "}
        {new Date(abuseCase.created_at).toLocaleString()}
      </p>

      <div>
        <p className="text-sm font-medium">Evidence</p>
        <pre className="mt-1 overflow-x-auto rounded-md bg-gray-50 p-3 text-xs">
          {JSON.stringify(abuseCase.evidence, null, 2)}
        </pre>
      </div>

      {abuseCase.status === "open" ? (
        <div className="flex flex-col gap-2">
          <textarea
            className="min-h-16 rounded-md border border-gray-300 px-3 py-2 text-sm"
            placeholder="Resolution note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex gap-2">
            <button
              type="button"
              disabled={saving}
              onClick={() => handleAction("block")}
              className="rounded-md bg-gray-900 px-5 py-2 text-white disabled:opacity-50"
            >
              {saving ? "Saving..." : "Block user"}
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() => handleAction("allow")}
              className="rounded-md border border-gray-300 px-5 py-2 disabled:opacity-50"
            >
              {saving ? "Saving..." : "Allow"}
            </button>
          </div>
        </div>
      ) : (
        <div className="text-sm text-gray-600">
          <p>
            Resolved{" "}
            {abuseCase.resolved_at ? new Date(abuseCase.resolved_at).toLocaleString() : ""}
            {abuseCase.resolved_by ? ` by ${abuseCase.resolved_by}` : ""}
          </p>
          {abuseCase.resolution_note && <p>Note: {abuseCase.resolution_note}</p>}
        </div>
      )}
    </div>
  );
}

function InstitutionDomains() {
  const [domains, setDomains] = useState<InstitutionDomain[]>([]);
  const [newDomain, setNewDomain] = useState("");
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    try {
      setDomains(await listInstitutionDomains());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load domains.");
    }
  }

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!newDomain.trim()) return;
    setAdding(true);
    setError(null);
    try {
      await addInstitutionDomain(newDomain.trim().toLowerCase());
      setNewDomain("");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add domain.");
    } finally {
      setAdding(false);
    }
  }

  async function handleDelete(id: string) {
    setError(null);
    try {
      await deleteInstitutionDomain(id);
      setDomains((ds) => ds.filter((d) => d.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete domain.");
    }
  }

  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-lg font-medium">Institution domains</h2>
      <p className="text-sm text-gray-600">
        Email domains accepted for institutional verification.
      </p>
      <form className="flex gap-2" onSubmit={handleAdd}>
        <input
          className="flex-1 rounded-md border border-gray-300 px-3 py-2"
          placeholder="e.g. iitb.ac.in"
          value={newDomain}
          onChange={(e) => setNewDomain(e.target.value)}
        />
        <button
          type="submit"
          disabled={adding || !newDomain.trim()}
          className="rounded-md bg-gray-900 px-5 py-2 text-white disabled:opacity-50"
        >
          {adding ? "Adding..." : "Add"}
        </button>
      </form>
      {error && <p className="text-sm text-red-600">{error}</p>}
      <div className="flex flex-col gap-2">
        {domains.map((domain) => (
          <div
            key={domain.id}
            className="flex items-center justify-between rounded-md border border-gray-200 p-3"
          >
            <div className="flex items-center gap-2">
              <span className="text-sm font-medium">{domain.domain}</span>
              {!domain.enabled && (
                <span className="rounded bg-gray-100 px-2 py-0.5 text-xs text-gray-600">
                  disabled
                </span>
              )}
            </div>
            <button
              type="button"
              className="text-sm text-red-600"
              onClick={() => handleDelete(domain.id)}
            >
              Delete
            </button>
          </div>
        ))}
        {domains.length === 0 && !error && (
          <p className="text-sm text-gray-500">No domains allowlisted yet.</p>
        )}
      </div>
    </section>
  );
}

export default function AdminAbusePage() {
  const [accessDenied, setAccessDenied] = useState(false);
  const [cases, setCases] = useState<AbuseCase[]>([]);
  const [total, setTotal] = useState(0);
  const [typeFilter, setTypeFilter] = useState<AbuseCaseType | "">("");
  const [statusFilter, setStatusFilter] = useState<AbuseCaseStatus | "">("");
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedCase, setSelectedCase] = useState<AbuseCase | null>(null);

  async function loadCases(nextOffset: number = offset) {
    setLoading(true);
    setError(null);
    try {
      const result = await listAbuseCases({
        type_filter: typeFilter || undefined,
        status_filter: statusFilter || undefined,
        limit: PAGE_SIZE,
        offset: nextOffset,
      });
      setCases(result.items);
      setTotal(result.total);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setAccessDenied(true);
      } else {
        setError(err instanceof Error ? err.message : "Failed to load abuse cases.");
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadCases(offset);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typeFilter, statusFilter, offset]);

  async function openCase(id: string) {
    try {
      setSelectedCase(await getAbuseCase(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load case detail.");
    }
  }

  async function handleResolved(updated: AbuseCase) {
    setSelectedCase(updated);
    await loadCases();
  }

  if (accessDenied) {
    return (
      <main className="mx-auto max-w-2xl px-6 py-10 flex flex-col gap-6">
        <div className="rounded-md border border-gray-200 p-4">
          <p className="font-medium">Admins only.</p>
          <p className="mt-1 text-sm text-gray-600">
            You need an admin account to view the abuse queue.
          </p>
        </div>
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-3xl px-6 py-10 flex flex-col gap-6">
      <h1 className="text-2xl font-semibold">Abuse queue</h1>

      <div className="flex flex-wrap gap-2">
        <select
          className="rounded-md border border-gray-300 px-3 py-2"
          value={typeFilter}
          onChange={(e) => {
            setTypeFilter(e.target.value as AbuseCaseType | "");
            setOffset(0);
          }}
        >
          {TYPE_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <select
          className="rounded-md border border-gray-300 px-3 py-2"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as AbuseCaseStatus | "");
            setOffset(0);
          }}
        >
          {STATUS_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </div>

      {error && <p className="text-sm text-red-600">{error}</p>}
      {!loading && <p className="text-sm text-gray-500">{total} cases</p>}

      <div className="overflow-x-auto rounded-md border border-gray-200">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-200 bg-gray-50 text-left">
              <th className="px-3 py-2 font-medium">Type</th>
              <th className="px-3 py-2 font-medium">User</th>
              <th className="px-3 py-2 font-medium">Status</th>
              <th className="px-3 py-2 font-medium">Created</th>
            </tr>
          </thead>
          <tbody>
            {cases.map((c) => (
              <tr
                key={c.id}
                className={`cursor-pointer border-b border-gray-100 last:border-b-0 hover:bg-gray-50 ${
                  selectedCase?.id === c.id ? "bg-gray-50" : ""
                }`}
                onClick={() => openCase(c.id)}
              >
                <td className="px-3 py-2">{c.type.replace(/_/g, " ")}</td>
                <td className="px-3 py-2 font-mono text-xs">{c.user_id.slice(0, 8)}</td>
                <td className="px-3 py-2">
                  <StatusBadge status={c.status} />
                </td>
                <td className="px-3 py-2 text-gray-600">
                  {new Date(c.created_at).toLocaleString()}
                </td>
              </tr>
            ))}
            {!loading && cases.length === 0 && (
              <tr>
                <td colSpan={4} className="px-3 py-4 text-center text-gray-500">
                  No cases match your filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="flex items-center gap-3">
        <button
          type="button"
          disabled={offset === 0 || loading}
          onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
          className="rounded-md border border-gray-300 px-4 py-1.5 text-sm disabled:opacity-50"
        >
          Previous
        </button>
        <span className="text-sm text-gray-500">
          {total === 0 ? "0" : `${offset + 1}–${Math.min(offset + PAGE_SIZE, total)}`} of {total}
        </span>
        <button
          type="button"
          disabled={offset + PAGE_SIZE >= total || loading}
          onClick={() => setOffset(offset + PAGE_SIZE)}
          className="rounded-md border border-gray-300 px-4 py-1.5 text-sm disabled:opacity-50"
        >
          Next
        </button>
      </div>

      {selectedCase && <CaseDetail abuseCase={selectedCase} onResolved={handleResolved} />}

      <hr className="border-gray-200" />

      <InstitutionDomains />
    </main>
  );
}
