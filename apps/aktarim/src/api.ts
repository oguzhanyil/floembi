// Yerel aktarım sunucusuyla (127.0.0.1) konuşma. Oturum anahtarı pencere adresinin #t= kısmıyla gelir;
// adres satırından silinip yalnızca bu sekmenin belleğinde tutulur.

const STORAGE = "floem.aktarim.oturum";

const token = (() => {
  const match = /[#&]t=([^&]+)/.exec(window.location.hash);
  if (match) {
    sessionStorage.setItem(STORAGE, match[1]);
    history.replaceState(null, "", window.location.pathname);
  }
  return sessionStorage.getItem(STORAGE) ?? "";
})();

export class ApiError extends Error {
  constructor(message: string, readonly detail = "", readonly code = "error", readonly status = 0) {
    super(message);
  }
}

export async function api<T>(method: "GET" | "POST", path: string, body: unknown = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: { "X-Floem-Oturum": token, ...(method === "POST" ? { "Content-Type": "application/json" } : {}) },
      body: method === "POST" ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Aktarım aracıyla bağlantı kesildi. Aracı yeniden açın.", "", "offline");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = (data as { error?: { message?: string; detail?: string; code?: string } }).error ?? {};
    throw new ApiError(error.message ?? `İstek başarısız (HTTP ${response.status})`, error.detail ?? "",
      error.code ?? "error", response.status);
  }
  return data as T;
}

export type Kind = "sqlserver" | "hana";
export type Auth = "windows" | "sql";

export interface ModuleInfo { id: string; ad: string; aciklama: string; zorunlu: boolean; tablolar: number; sayfalar: number }
export interface PackageInfo { id: string; ad: string; surum: string; moduller: ModuleInfo[] }

export interface Settings {
  tur: Kind; sunucu: string; kimlik: Auth; kullanici: string; veritabani: string;
  merkez_adresi: string; merkez_etkin: boolean; yerel_etkin: boolean; yerel_klasor: string;
}

export interface Start {
  surum: string; baslik: string; paketler: Record<Kind, PackageInfo>; ayarlar: Partial<Settings>;
  anahtar_kayitli: boolean; varsayilan_adres: string; varsayilan_klasor: string; desktop: boolean; bilgisayar: string;
}

export interface Company { veritabani: string; ad: string }
export interface Connected { sunucu_bilgisi: { surum: string; urun: string; oturum: string }; sirketler: Company[]; listelendi: boolean }

export interface ModuleCheck { id: string; ad: string; zorunlu: boolean; ok: boolean; tables: number; errors: { table: string; error: string }[] }
export interface CheckResult { ok: boolean; modules: ModuleCheck[] }

export interface KeyCheck { ad: string; son: string | null; adres: string; sayfa: string }

export interface Result {
  dosya: string | null; ad: string; tablo: number; satir: number; boyut: number; sure: number;
  moduller: string[]; atlanan: string[]; bos_tablolar: string[]; uyarilar: string[];
  merkez: { adres: string; sayfa: string; dosya: string } | null;
}

export type Phase = "bekliyor" | "okuma" | "gonderim" | "bitti" | "hata" | "iptal";

export interface Progress {
  asama: Phase;
  tablolar?: { ad: string; durum: "pending" | "running" | "done" | "failed" | "cancelled"; satir: number; hata: string | null }[];
  gonderilen?: number; boyut?: number; sure?: number; iptal_istendi?: boolean;
  sonuc?: Result | null; hata?: { message: string; detail: string; gonderim?: boolean } | null;
}
