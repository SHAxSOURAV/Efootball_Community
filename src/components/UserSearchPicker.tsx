"use client";

import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Check, Loader2, Search, X } from "lucide-react";
import { adminUserService } from "@/services/admin_api";
import type { AdminUserRecord } from "@/types";

interface Props {
  value: string;
  selectedUser: AdminUserRecord | null;
  onSelect: (user: AdminUserRecord | null, idValue: string) => void;
  placeholder?: string;
  required?: boolean;
}

const OBJECT_ID_RE = /^[a-fA-F0-9]{24}$/;

function UserAvatar({ user }: { user: AdminUserRecord }) {
  const initial = (user.name?.[0] || user.email?.[0] || "U").toUpperCase();
  return (
    <div className="w-9 h-9 rounded-full bg-surface overflow-hidden shrink-0 flex items-center justify-center border border-ink/5">
      {user.profile_image ? (
        <img
          src={user.profile_image}
          alt={user.name || user.email}
          width={36}
          height={36}
          className="w-9 h-9 object-cover"
        />
      ) : (
        <span className="text-xs font-extrabold text-brand">{initial}</span>
      )}
    </div>
  );
}

export function UserSearchPicker({
  value,
  selectedUser,
  onSelect,
  placeholder = "Search user by full name or email...",
  required = true,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [searchInput, setSearchInput] = useState("");
  const [debouncedTerm, setDebouncedTerm] = useState("");
  const [dropdownOpen, setDropdownOpen] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedTerm(searchInput.trim());
    }, 250);
    return () => clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    if (!dropdownOpen) return;
    const handlePointerDown = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    return () => document.removeEventListener("mousedown", handlePointerDown);
  }, [dropdownOpen]);

  const usersQuery = useQuery({
    queryKey: ["admin-user-picker", debouncedTerm],
    queryFn: ({ signal }) =>
      adminUserService.getUsers(
        {
          page: 1,
          limit: 8,
          role: "USER",
          skipCount: true,
          searchTerm: debouncedTerm || undefined,
        },
        signal
      ),
    enabled: dropdownOpen && !selectedUser,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });

  if (selectedUser) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-2xl bg-surface px-3.5 py-2.5 border border-ink/10">
        <div className="flex items-center gap-3 min-w-0">
          <UserAvatar user={selectedUser} />
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="text-sm font-bold text-ink truncate">
                {selectedUser.name || "Unnamed Player"}
              </span>
              {selectedUser.isBlocked ? (
                <span className="px-1.5 py-0.5 rounded-full bg-brand-tint text-brand text-[10px] font-bold">
                  Banned
                </span>
              ) : null}
            </div>
            <p className="text-xs text-ink-secondary truncate">
              {selectedUser.email}
            </p>
            <p className="text-[10px] font-mono text-ink-muted truncate">
              {selectedUser.authId}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => {
            onSelect(null, "");
            setSearchInput("");
            setDropdownOpen(true);
          }}
          aria-label="Clear selected user"
          className="w-8 h-8 rounded-full bg-canvas flex items-center justify-center text-ink-secondary hover:text-ink shrink-0"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>
    );
  }

  const users = usersQuery.data?.data ?? [];
  const trimmedInput = searchInput.trim();
  const isDirectObjectId = OBJECT_ID_RE.test(trimmedInput);

  return (
    <div ref={containerRef} className="relative space-y-1.5">
      <div className="flex items-center gap-2.5 bg-surface rounded-2xl px-3.5 h-11 border border-transparent focus-within:border-ink/15">
        <Search className="w-4 h-4 text-ink-muted shrink-0" />
        <input
          type="text"
          value={searchInput}
          onFocus={() => setDropdownOpen(true)}
          onChange={(e) => {
            const next = e.target.value;
            setSearchInput(next);
            setDropdownOpen(true);
            const cleaned = next.trim();
            onSelect(null, OBJECT_ID_RE.test(cleaned) ? cleaned : "");
          }}
          placeholder={placeholder}
          className="w-full bg-transparent text-sm text-ink placeholder:text-ink-muted outline-none"
        />
        {usersQuery.isFetching ? (
          <Loader2 className="w-4 h-4 text-ink-muted animate-spin shrink-0" />
        ) : searchInput ? (
          <button
            type="button"
            onClick={() => {
              setSearchInput("");
              onSelect(null, "");
            }}
            className="text-ink-muted hover:text-ink"
            aria-label="Clear search"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        ) : null}
      </div>

      {required ? (
        <input
          type="text"
          tabIndex={-1}
          aria-hidden
          value={value}
          onChange={() => {}}
          required
          className="sr-only"
        />
      ) : null}

      {dropdownOpen ? (
        <div className="max-h-56 overflow-y-auto rounded-2xl bg-canvas border border-ink/10 shadow-xl divide-y divide-surface">
          {isDirectObjectId ? (
            <button
              type="button"
              onClick={() => {
                onSelect(null, trimmedInput);
                setDropdownOpen(false);
              }}
              className="w-full flex items-center justify-between gap-2 px-3.5 py-2.5 text-left hover:bg-surface/70 transition"
            >
              <div className="min-w-0">
                <p className="text-xs font-bold text-ink">Use pasted Auth ID</p>
                <p className="text-[11px] font-mono text-ink-secondary truncate">
                  {trimmedInput}
                </p>
              </div>
              <Check className="w-4 h-4 text-brand shrink-0" />
            </button>
          ) : null}

          {usersQuery.isLoading && users.length === 0 ? (
            <div className="px-4 py-3 text-xs text-ink-secondary">
              Searching players...
            </div>
          ) : users.length === 0 ? (
            <div className="px-4 py-3 text-xs text-ink-secondary">
              No matching users found.
            </div>
          ) : (
            users.map((user) => (
              <button
                key={user.authId}
                type="button"
                onClick={() => {
                  onSelect(user, user.authId);
                  setSearchInput("");
                  setDropdownOpen(false);
                }}
                className="w-full flex items-center gap-3 px-3.5 py-2.5 text-left hover:bg-surface/70 transition"
              >
                <UserAvatar user={user} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <span className="text-sm font-semibold text-ink truncate">
                      {user.name || "Unnamed Player"}
                    </span>
                    {user.isBlocked ? (
                      <span className="px-1.5 py-0.5 rounded-full bg-brand-tint text-brand text-[10px] font-bold">
                        Banned
                      </span>
                    ) : null}
                  </div>
                  <p className="text-xs text-ink-secondary truncate">
                    {user.email}
                  </p>
                </div>
                <span className="text-[11px] font-semibold text-ink-muted shrink-0">
                  Select
                </span>
              </button>
            ))
          )}
        </div>
      ) : null}
    </div>
  );
}
