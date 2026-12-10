"use client";

import { AdminPostList } from "@/components/AdminPostList";
import { DashboardShell } from "@/components/DashboardShell";

export default function PostsPage() {
  return (
    <DashboardShell>
      <div className="mb-6">
        <h1 className="text-2xl lg:text-3xl font-extrabold tracking-tight text-ink">
          Posts
        </h1>
      </div>

      <AdminPostList showAuthorLink />
    </DashboardShell>
  );
}
