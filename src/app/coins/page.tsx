"use client";

import { CoinManagement } from "@/components/CoinManagement";
import { DashboardShell } from "@/components/DashboardShell";

export default function CoinsPage() {
  return (
    <DashboardShell>
      <div className="mb-6">
        <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
          Coins &amp; bKash Top-Ups
        </h1>
        <p className="text-sm text-ink-secondary mt-1">
          Verify bKash TrxIDs, edit approved coin credits, inspect Android device/IP telemetry, and apply time-based fraud bans.
        </p>
      </div>

      <CoinManagement />
    </DashboardShell>
  );
}
