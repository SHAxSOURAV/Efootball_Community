"use client";

import { useState } from "react";
import { Upload, X } from "lucide-react";
import { adminGiveawayService } from "@/services/admin_api";
import type { GiveawayRecord } from "@/types";

interface Props {
  initial?: GiveawayRecord | null;
  onClose: () => void;
  onSaved: () => void;
}

function toLocalInputValue(iso?: string | null): string {
  const d = iso ? new Date(iso) : new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}

function defaultEndInput(): string {
  const d = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000);
  return toLocalInputValue(d.toISOString());
}

export function GiveawayFormModal({ initial, onClose, onSaved }: Props) {
  const isEdit = Boolean(initial);
  const [title, setTitle] = useState(initial?.title ?? "");
  const [prizeSummary, setPrizeSummary] = useState(initial?.prizeSummary ?? "");
  const [efootballId, setEfootballId] = useState(initial?.efootballId ?? "");
  const [gameplanScreenshot, setGameplanScreenshot] = useState(
    initial?.gameplanScreenshot ?? ""
  );
  const [description, setDescription] = useState(initial?.description ?? "");
  const [rules, setRules] = useState(
    initial?.rules ??
      "No purchase necessary. Free daily Sparks available. Apple and Google are not sponsors."
  );
  const [currencyMode, setCurrencyMode] = useState<"sparks_and_coin" | "coin_only">(
    initial?.currencyMode ?? "sparks_and_coin"
  );
  const [entryPriceSparks, setEntryPriceSparks] = useState(
    String(initial?.entryPriceSparks ?? 10)
  );
  const [entryPriceCoins, setEntryPriceCoins] = useState(
    String(initial?.entryPriceCoins ?? 1)
  );
  const [entryMode, setEntryMode] = useState<"single" | "multi">(
    initial?.maxEntriesPerUser === 1 ? "single" : "multi"
  );
  const [maxEntriesPerUser, setMaxEntriesPerUser] = useState(
    initial?.maxEntriesPerUser && initial.maxEntriesPerUser !== 1
      ? String(initial.maxEntriesPerUser)
      : ""
  );
  const [winnerCount, setWinnerCount] = useState(
    String(initial?.winnerCount ?? 1)
  );
  const [startAt, setStartAt] = useState(toLocalInputValue(initial?.startAt));
  const [endAt, setEndAt] = useState(
    initial?.endAt ? toLocalInputValue(initial.endAt) : defaultEndInput()
  );
  const [publishNow, setPublishNow] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleUploadScreenshot = async (file: File) => {
    setError(null);
    setUploading(true);
    try {
      const sigRes = await adminGiveawayService.getUploadSignature();
      const sig = sigRes.data as Record<string, unknown>;
      if (!sig?.configured) {
        setError("Cloudinary upload is not configured on the backend.");
        return;
      }
      const fd = new FormData();
      fd.append("file", file);
      fd.append("api_key", String(sig.apiKey));
      fd.append("timestamp", String(sig.timestamp));
      fd.append("signature", String(sig.signature));
      fd.append("folder", String(sig.folder));
      if (sig.transformation) {
        fd.append("transformation", String(sig.transformation));
      }
      const res = await fetch(String(sig.uploadUrl), {
        method: "POST",
        body: fd,
      });
      const data = await res.json();
      if (!res.ok || !data?.secure_url) {
        throw new Error(data?.error?.message || "Image upload failed");
      }
      setGameplanScreenshot(String(data.secure_url));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload image");
    } finally {
      setUploading(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const cleanedTitle = title.trim();
    const cleanedPrize = prizeSummary.trim();
    const startDate = new Date(startAt);
    const endDate = new Date(endAt);

    if (cleanedTitle.length < 3) {
      setError("Title must be at least 3 characters.");
      return;
    }
    if (cleanedPrize.length < 2) {
      setError("Prize summary must be at least 2 characters.");
      return;
    }
    if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime())) {
      setError("Please provide valid Start At and End At dates.");
      return;
    }
    if (endDate <= startDate) {
      setError("End At must be after Start At (check AM/PM if using today's date).");
      return;
    }

    setSaving(true);
    try {
      const resolvedMaxPerUser =
        entryMode === "single"
          ? 1
          : maxEntriesPerUser.trim()
          ? Number(maxEntriesPerUser)
          : null;

      const parsedSparks = Number(entryPriceSparks || 0);
      const parsedCoins = Number(entryPriceCoins || 0);
      if (currencyMode === "sparks_and_coin" && parsedSparks > 0 && parsedSparks % 10 !== 0) {
        setError("Entry price in Sparks must be a multiple of 10 (1 COIN = 10 Sparks).");
        setSaving(false);
        return;
      }
      if (currencyMode === "coin_only" && parsedCoins < 1) {
        setError("COIN-only giveaways require at least 1 COIN per entry.");
        setSaving(false);
        return;
      }

      const payload: Record<string, unknown> = {
        title: cleanedTitle,
        prizeSummary: cleanedPrize,
        efootballId: efootballId.trim() || null,
        gameplanScreenshot: gameplanScreenshot.trim() || null,
        description: description.trim() || null,
        rules: rules.trim() || null,
        currencyMode,
        entryPriceSparks: currencyMode === "coin_only" ? 0 : parsedSparks,
        entryPriceCoins:
          currencyMode === "coin_only"
            ? parsedCoins
            : parsedSparks > 0
            ? parsedSparks / 10
            : 0,
        maxEntriesPerUser: resolvedMaxPerUser,
        maxEntriesPerRequest: entryMode === "single" ? 1 : 100,
        winnerCount: Number(winnerCount || 1),
        startAt: startDate.toISOString(),
        endAt: endDate.toISOString(),
      };

      if (isEdit && initial) {
        if (entryMode === "multi" && !maxEntriesPerUser.trim()) {
          payload.clearMaxEntriesPerUser = true;
        }
        await adminGiveawayService.update(initial._id, payload);
      } else {
        payload.publishNow = publishNow;
        await adminGiveawayService.create(payload);
      }
      onSaved();
    } catch (err: unknown) {
      const resp = (err as {
        response?: {
          data?: {
            message?: string;
            errorMessages?: Array<{ path?: string; message?: string }>;
          };
        };
        message?: string;
      })?.response?.data;
      const firstDetail = resp?.errorMessages?.[0];
      const detailText = firstDetail?.message
        ? firstDetail.path
          ? `${firstDetail.path}: ${firstDetail.message}`
          : firstDetail.message
        : null;
      const msg = detailText || resp?.message || "Failed to save giveaway";
      setError(msg);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-ink/40 flex items-center justify-center p-4">
      <div className="bg-canvas rounded-2xl w-full max-w-2xl max-h-[90vh] overflow-y-auto p-6">
        <div className="flex items-center justify-between mb-5">
          <h2 className="text-lg font-bold text-ink">
            {isEdit ? "Edit Giveaway" : "New Giveaway"}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-2 rounded-full bg-surface text-ink-secondary hover:text-ink"
          >
            <X className="w-4 h-4" strokeWidth={1.75} />
          </button>
        </div>

        {error ? (
          <div className="mb-4 px-4 py-3 rounded-xl bg-brand-tint text-brand text-xs font-semibold">
            {error}
          </div>
        ) : null}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
                Title
              </label>
              <input
                required
                minLength={3}
                maxLength={140}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="3200+ Epic Squad Account"
                className="w-full px-3.5 py-2.5 rounded-xl bg-surface text-sm text-ink outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
                Prize Summary
              </label>
              <input
                required
                minLength={2}
                maxLength={200}
                value={prizeSummary}
                onChange={(e) => setPrizeSummary(e.target.value)}
                placeholder="Full Konami ID + 500 Coins"
                className="w-full px-3.5 py-2.5 rounded-xl bg-surface text-sm text-ink outline-none"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
                Showcase eFootball ID
              </label>
              <input
                value={efootballId}
                onChange={(e) => setEfootballId(e.target.value)}
                placeholder="ASAA-000-000-000"
                className="w-full px-3.5 py-2.5 rounded-xl bg-surface text-sm text-ink outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
                Gameplan Screenshot
              </label>
              <div className="flex items-center gap-2">
                <input
                  value={gameplanScreenshot}
                  onChange={(e) => setGameplanScreenshot(e.target.value)}
                  placeholder="https://res.cloudinary.com/..."
                  className="flex-1 px-3.5 py-2.5 rounded-xl bg-surface text-sm text-ink outline-none"
                />
                <label className="px-3 py-2.5 rounded-xl bg-surface text-xs font-semibold text-ink cursor-pointer hover:bg-surface/80 flex items-center gap-1.5">
                  <Upload className="w-3.5 h-3.5" strokeWidth={1.75} />
                  {uploading ? "..." : "Upload"}
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    disabled={uploading}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) handleUploadScreenshot(f);
                    }}
                  />
                </label>
              </div>
            </div>
          </div>

          <div className="p-4 rounded-xl bg-surface space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-ink">Entry Mode</span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setEntryMode("single")}
                  className={`px-3 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                    entryMode === "single"
                      ? "bg-brand text-white"
                      : "bg-canvas text-ink-secondary"
                  }`}
                >
                  Single entry (1 per user)
                </button>
                <button
                  type="button"
                  onClick={() => setEntryMode("multi")}
                  className={`px-3 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                    entryMode === "multi"
                      ? "bg-brand text-white"
                      : "bg-canvas text-ink-secondary"
                  }`}
                >
                  Multi-entry
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold text-ink">Currency Mode</span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setCurrencyMode("sparks_and_coin")}
                  className={`px-3 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                    currencyMode === "sparks_and_coin"
                      ? "bg-brand text-white"
                      : "bg-canvas text-ink-secondary"
                  }`}
                >
                  Sparks &amp; COIN
                </button>
                <button
                  type="button"
                  onClick={() => setCurrencyMode("coin_only")}
                  className={`px-3 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                    currencyMode === "coin_only"
                      ? "bg-brand text-white"
                      : "bg-canvas text-ink-secondary"
                  }`}
                >
                  COIN Only
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {currencyMode === "coin_only" ? (
                <div>
                  <label className="block text-xs font-semibold text-ink-secondary mb-1">
                    Price / Entry (COIN)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={10000}
                    required
                    value={entryPriceCoins}
                    onChange={(e) => setEntryPriceCoins(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl bg-canvas text-sm text-ink tabular-nums outline-none"
                  />
                </div>
              ) : (
                <div>
                  <label className="block text-xs font-semibold text-ink-secondary mb-1">
                    Price (Sparks, ×10 · {Number(entryPriceSparks || 0) / 10} COIN)
                  </label>
                  <input
                    type="number"
                    min={0}
                    step={10}
                    max={100000}
                    required
                    value={entryPriceSparks}
                    onChange={(e) => setEntryPriceSparks(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl bg-canvas text-sm text-ink tabular-nums outline-none"
                  />
                </div>
              )}
              <div>
                <label className="block text-xs font-semibold text-ink-secondary mb-1">
                  Max Entries / User
                </label>
                {entryMode === "single" ? (
                  <input
                    disabled
                    value="1 (Single entry)"
                    className="w-full px-3 py-2 rounded-xl bg-canvas/60 text-sm text-ink-muted outline-none"
                  />
                ) : (
                  <input
                    type="number"
                    min={1}
                    max={100000}
                    value={maxEntriesPerUser}
                    onChange={(e) => setMaxEntriesPerUser(e.target.value)}
                    placeholder="Unlimited"
                    className="w-full px-3 py-2 rounded-xl bg-canvas text-sm text-ink tabular-nums outline-none"
                  />
                )}
              </div>
              <div>
                <label className="block text-xs font-semibold text-ink-secondary mb-1">
                  Winners
                </label>
                <input
                  type="number"
                  min={1}
                  max={20}
                  required
                  value={winnerCount}
                  onChange={(e) => setWinnerCount(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-canvas text-sm text-ink tabular-nums outline-none"
                />
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
                Start At
              </label>
              <input
                type="datetime-local"
                required
                value={startAt}
                onChange={(e) => setStartAt(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-xl bg-surface text-sm text-ink tabular-nums outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
                End At
              </label>
              <input
                type="datetime-local"
                required
                value={endAt}
                onChange={(e) => setEndAt(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-xl bg-surface text-sm text-ink tabular-nums outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
              Description
            </label>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Squad highlights, manager, and account details"
              className="w-full px-3.5 py-2.5 rounded-xl bg-surface text-sm text-ink outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-ink-secondary mb-1.5">
              Official Rules
            </label>
            <textarea
              rows={2}
              value={rules}
              onChange={(e) => setRules(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-xl bg-surface text-sm text-ink outline-none"
            />
          </div>

          {!isEdit ? (
            <label className="flex items-center gap-2 text-xs font-semibold text-ink">
              <input
                type="checkbox"
                checked={publishNow}
                onChange={(e) => setPublishNow(e.target.checked)}
                className="rounded accent-brand"
              />
              Publish immediately (activates when Start At is reached)
            </label>
          ) : null}

          <div className="flex items-center justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2.5 rounded-full bg-surface text-xs font-semibold text-ink-secondary hover:text-ink"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving || uploading}
              className="px-5 py-2.5 rounded-full bg-brand text-xs font-semibold text-white disabled:opacity-60"
            >
              {saving ? "Saving..." : isEdit ? "Save Changes" : "Create Giveaway"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
