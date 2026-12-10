import { FloemIcon } from "@floem/report/src/FloemIcon";
import { useState } from "react";
import { useSession } from "./session";

/**
 * Yayımlanmış raporu ya da anlam modelini .floem olarak indirir; dosya Floem BI Desktop'ta
 * çift tıklamayla açılır. Sunucu yetkiyi denetleyip kısa ömürlü bir bağlantı verir, tarayıcı
 * dosyayı belleğe almadan doğrudan indirir.
 */
export function FloemDownloadButton({ kind, id, name, className, onError }: {
  kind: "reports" | "datasets"; id: number; name: string; className?: string; onError(e: unknown): void;
}) {
  const { client, guard } = useSession();
  const [busy, setBusy] = useState(false);
  const what = kind === "reports" ? "Raporu" : "Anlam modelini";
  return (
    <button type="button" className={className} disabled={busy}
      title={`${what} verisiyle birlikte .floem olarak indir; Floem BI Desktop'ta açılır`}
      aria-label={`${name} · Desktop için indir (.floem)`}
      onClick={async () => {
        setBusy(true);
        try {
          const { url, filename } = await guard(client.floemDownload(kind, id));
          const link = document.createElement("a");
          link.href = url;
          link.download = filename;
          document.body.appendChild(link);
          link.click();
          link.remove();
        } catch (e) {
          onError(e);
        } finally {
          setBusy(false);
        }
      }}>
      <FloemIcon name="download" /><span>{busy ? "Hazırlanıyor…" : "Desktop için indir"}</span>
    </button>
  );
}
