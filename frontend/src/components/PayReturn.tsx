// The page Stripe sends the person back to (R279): /wallet/return?result=success|cancel. Success never grants anything by itself: it waits for the plan the server has read from Stripe's own
// webhook (poll the plan a few times), and says plainly if that takes longer. Cancel says nothing was charged.
import { useEffect, useState } from "react";
import { getPlanView, planReady, returnState } from "../lib/pay";
import type { ReturnState } from "../lib/pay";
import { useLocale } from "../lib/useLocale";

export const POLL_MS = 2500;
export const POLL_TRIES = 8;

export function ReturnView({ t, state, status, plan }: { t: (k: string, p?: Record<string, string | number>) => string; state: ReturnState; status: "waiting" | "done" | "late"; plan: string | null }) {
  if (state === "cancel") {
    return <section className="page page-narrow credits"><h1 className="h1">{t("wallet.pay_return_cancel_title")}</h1><p className="credits-line" role="status">{t("wallet.pay_return_cancel")}</p><p><a className="btn btn-primary" href="/wallet/plans">{t("wallet.pay_return_plans")}</a></p></section>;
  }
  return (
    <section className="page page-narrow credits">
      <h1 className="h1">{t("wallet.pay_return_ok_title")}</h1>
      <p className="credits-line" role="status" aria-live="polite">{status === "waiting" ? t("wallet.pay_return_setting_up") : status === "done" ? t("wallet.pay_return_done", { plan: plan ?? "" }) : t("wallet.pay_return_late")}</p>
      <p><a className="btn btn-primary" href="/wallet">{t("wallet.pay_back")}</a></p>
    </section>
  );
}

export default function PayReturn() {
  const { t } = useLocale();
  const [state] = useState<ReturnState>(() => (typeof window === "undefined" ? "none" : returnState(window.location.search)));
  const [status, setStatus] = useState<"waiting" | "done" | "late">("waiting");
  const [plan, setPlan] = useState<string | null>(null);
  useEffect(() => {
    if (state !== "success") return;
    let stop = false;
    (async () => {
      for (let i = 0; i < POLL_TRIES && !stop; i++) {
        const v = await getPlanView();
        if (planReady(v)) { setPlan(v.current?.name ?? null); setStatus("done"); return; }
        await new Promise((r) => setTimeout(r, POLL_MS));
      }
      if (!stop) setStatus("late");
    })();
    return () => { stop = true; };
  }, [state]);
  return <ReturnView t={t} state={state === "none" ? "cancel" : state} status={status} plan={plan} />;
}
