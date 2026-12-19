import type { AiStatus } from "@floem/client";
import { useEffect, useState } from "react";

type StatusSource = { aiStatus(): Promise<AiStatus> };

// Oturum başına bir kez sorulur; sunucuya model sonradan kurulursa sayfa yenilenince görünür.
const known = new WeakMap<StatusSource, Promise<boolean>>();

/** Floem.ai bu sunucuda kurulu mu. Kurulu değilse (Floem.ai şimdilik Desktop'ta çalışıyor) web düğmeleri gösterilmez. */
export function useAiAvailable(client: StatusSource): boolean {
  const [available, setAvailable] = useState(false);
  useEffect(() => {
    let live = true;
    let request = known.get(client);
    if (!request) {
      request = client.aiStatus().then((s) => s.state !== "unconfigured", () => false);
      known.set(client, request);
    }
    void request.then((on) => { if (live) setAvailable(on); });
    return () => { live = false; };
  }, [client]);
  return available;
}
