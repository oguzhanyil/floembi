import { DesktopClient, FloemApiError, type ConnectorType } from "@floem/client";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

const ClientContext = createContext<DesktopClient | null>(null);

export function ClientProvider({ children }: { children: ReactNode }) {
  const [client, setClient] = useState<DesktopClient | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!window.floem) {
      setError("Bu sayfa Floem BI Desktop içinde açılmalı (Electron köprüsü bulunamadı).");
      return;
    }
    window.floem
      .getConfig()
      .then((cfg) => setClient(new DesktopClient(cfg.baseUrl, cfg.token)))
      .catch((e) => setError(String(e)));
  }, []);

  if (error) return <div className="boot boot-error">{error}</div>;
  if (!client) return <div className="boot">Floem BI başlatılıyor…</div>;
  return <ClientContext.Provider value={client}>{children}</ClientContext.Provider>;
}

export function useClient(): DesktopClient {
  const c = useContext(ClientContext);
  if (!c) throw new Error("ClientProvider eksik");
  return c;
}

export interface UiError {
  message: string;
  detail?: string;
  code?: string;
}

export function toUiError(e: unknown): UiError {
  if (e instanceof FloemApiError) return { message: e.message, detail: e.detail, code: e.code };
  return { message: "Beklenmeyen hata", detail: String(e) };
}

export function useConnectorCatalog() {
  const client = useClient();
  const [types, setTypes] = useState<ConnectorType[] | null>(null);
  const [error, setError] = useState<UiError | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setTypes(null);
    setError(null);
    client.listConnectorTypes().then(result => { if (active) setTypes(result); })
      .catch(err => { if (active) setError(toUiError(err)); });
    return () => { active = false; };
  }, [client, attempt]);
  return { types, error, retry: () => setAttempt(n => n + 1),
    label: (kind: string) => types?.find(type => type.kind === kind)?.label ?? kind };
}
