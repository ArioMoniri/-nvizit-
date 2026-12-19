/** Why the login page is shown (`/giris?neden=<code>`). Plain module: used by the server page and the browser. */
const REASONS: Record<string, string> = {
  anahtar: "Bu konsola yalnızca güvenlik anahtarı (WebAuthn) ile girilebilir. Lütfen anahtarınızla yeniden giriş yapın.",
  rol: "Hesabınızın izleme merkezi rolü yok. Erişim için platform operatörüne başvurun.",
  sure: "Oturumunuz sona erdi. Devam etmek için yeniden giriş yapın.",
  hata: "Giriş tamamlanamadı. Lütfen yeniden deneyin.",
};

export function loginReason(code: string | null | undefined): string | undefined {
  return code ? REASONS[code] : undefined;
}
