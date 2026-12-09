"use client";

import { useState } from "react";
export function ConfirmDialog({ trigger, title, description, confirmLabel = "Confirmer", onConfirm }: { trigger: React.ReactNode; title: string; description: string; confirmLabel?: string; onConfirm: () => void | Promise<void> }) {
  const [open, setOpen] = useState(false);
  return <><span onClick={() => setOpen(true)}>{trigger}</span>{open && <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/45 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false); }}><section role="dialog" aria-modal="true" aria-labelledby="confirm-title" className="panel w-full max-w-md p-6 shadow-soft"><h2 id="confirm-title" className="text-lg font-semibold">{title}</h2><p className="mt-2 text-sm muted">{description}</p><div className="mt-6 flex justify-end gap-2"><button onClick={() => setOpen(false)} className="rounded-xl border border-[var(--border)] px-4 py-2 text-sm">Annuler</button><button onClick={async () => { await onConfirm(); setOpen(false); }} className="button-primary rounded-xl px-4 py-2 text-sm font-semibold">{confirmLabel}</button></div></section></div>}</>;
}
