// Can this account make a video here? One wallet read, the same rule as Create (lib/plan.ts createLock), for the screens that would otherwise send a locked account to a button that leads nowhere
// (the Videos page with no videos). "loading" until the wallet is read; a wallet that cannot be read means "open": the button stays and Create itself explains (never a guess that hides it).
import { useEffect, useState } from "react";
import { getWallet } from "../../lib/api";
import type { Wallet } from "../../lib/api";
import { createLock } from "../../lib/plan";
import type { CreateLock } from "../../lib/plan";

export interface CreateGate { state: "loading" | "open" | "locked"; lock: CreateLock | null; wallet: Wallet | null }

export function useCreateGate(): CreateGate {
  const [g, setG] = useState<CreateGate>({ state: "loading", lock: null, wallet: null });
  useEffect(() => {
    let alive = true;
    void getWallet().then((w) => {
      if (!alive) return;
      const lock = w ? createLock(w, undefined) : null;
      setG({ state: lock ? "locked" : "open", lock, wallet: w });
    });
    return () => { alive = false; };
  }, []);
  return g;
}
