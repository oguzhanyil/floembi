import type { AiStatus } from "@floem/client";
import { useEffect, useRef, useState } from "react";

export const STATE_TEXT: Record<AiStatus["state"], string> = {
  unconfigured: "Kurulu değil", off: "Kapalı", starting: "Model yükleniyor…", ready: "Hazır", failed: "Başlatılamadı",
};

export function describeError(e: unknown) {
  if (e && typeof e === "object" && "message" in e && typeof (e as { message: unknown }).message === "string") return (e as Error).message;
  return String(e);
}

/** Model durumunu izler: açılışta modeli belleğe almaya başlar, yüklenirken 2 sn'de bir sorar.
 *  Kaynak ilk çizimde okunur; çağıranın her çizimde yeni nesne vermesi modeli yeniden başlatmaz. */
export function useAiStatus(source: { status(): Promise<AiStatus>; warm(): Promise<AiStatus> }) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const first = useRef(source);
  useEffect(() => {
    const s0 = first.current;
    let active = true, timer = 0;
    const poll = (s: AiStatus) => {
      if (!active) return;
      setStatus(s);
      if (s.state === "starting") timer = window.setTimeout(() => void s0.status().then(poll).catch(() => {}), 2000);
    };
    s0.warm().then(poll).catch((e) => active && setStatus({ state: "failed", model: "", device: "", message: describeError(e) }));
    return () => { active = false; window.clearTimeout(timer); };
  }, []);
  return [status, setStatus] as const;
}

/** İstek sürerken geçen saniye. */
export function useElapsed(busy: boolean) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!busy) return;
    setElapsed(0);
    const started = Date.now();
    const t = window.setInterval(() => setElapsed(Math.round((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(t);
  }, [busy]);
  return elapsed;
}

export function AiStateBadge({ status }: { status: AiStatus | null }) {
  return <span className={`ai-state ${status?.state ?? "off"}`} title={status?.message || undefined}>
    {status ? STATE_TEXT[status.state] : "Denetleniyor…"}{status?.model ? ` · ${status.model}` : ""}{status?.device ? ` · ${status.device}` : ""}
  </span>;
}
