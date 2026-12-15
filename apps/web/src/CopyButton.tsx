import { FloemIcon } from "@floem/report/src/FloemIcon";
import { useState } from "react";

/** Değeri panoya kopyalar; kısa süre "Kopyalandı" gösterir. label ekran okuyucu içindir ("Adresi", "Anahtarı"). */
export function CopyButton({ value, label }: { value: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" className="link copy-button" aria-label={`${label} kopyala`} onClick={() => {
      void navigator.clipboard?.writeText(value).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); });
    }}>
      <FloemIcon name={done ? "check" : "copy"} size={16} />{done ? "Kopyalandı" : "Kopyala"}
    </button>
  );
}
