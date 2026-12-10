/**
 * Sealed cookies: AES-256-GCM over deflated JSON, key derived with HKDF-SHA-256 from SESSION_SECRET.
 * Uses Web Crypto only, so the same code runs in route handlers and in the proxy.
 */

export const SESSION_COOKIE = "__Host-klinik_session";
export const LOGIN_COOKIE = "__Host-klinik_oidc";

export interface ClinicianSession {
  /** OIDC subject. */
  sub: string;
  name: string;
  department: { code: string; name_tr: string } | null;
  accessToken: string;
  /** Epoch seconds. */
  accessExpiresAt: number;
  refreshToken: string;
  /** Epoch seconds. */
  refreshExpiresAt: number;
}

export interface LoginState {
  state: string;
  nonce: string;
  verifier: string;
  returnTo: string;
  /** Epoch seconds. */
  createdAt: number;
}

const VERSION = "v1";
const keyCache = new Map<string, Promise<CryptoKey>>();

function deriveKey(secret: string, purpose: string): Promise<CryptoKey> {
  const cacheKey = `${purpose}\u0000${secret}`;
  let key = keyCache.get(cacheKey);
  if (!key) {
    key = (async () => {
      const material = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), "HKDF", false, ["deriveKey"]);
      return crypto.subtle.deriveKey(
        { name: "HKDF", hash: "SHA-256", salt: new TextEncoder().encode("onvizit-klinik"), info: new TextEncoder().encode(purpose) },
        material,
        { name: "AES-GCM", length: 256 },
        false,
        ["encrypt", "decrypt"],
      );
    })();
    keyCache.set(cacheKey, key);
  }
  return key;
}

export function toBase64Url(bytes: Uint8Array): string {
  let binary = "";
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function fromBase64Url(text: string): Uint8Array<ArrayBuffer> {
  const padded = text.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(text.length / 4) * 4, "=");
  const binary = atob(padded);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) out[i] = binary.charCodeAt(i);
  return out;
}

async function transform(data: Uint8Array<ArrayBuffer>, stream: CompressionStream | DecompressionStream): Promise<Uint8Array<ArrayBuffer>> {
  const piped = new Blob([data]).stream().pipeThrough(stream);
  return new Uint8Array(await new Response(piped).arrayBuffer());
}

export async function seal(value: unknown, secret: string, purpose: string): Promise<string> {
  const key = await deriveKey(secret, purpose);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const plain = await transform(new TextEncoder().encode(JSON.stringify(value)), new CompressionStream("deflate-raw"));
  const cipher = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, plain));
  return `${VERSION}.${toBase64Url(iv)}.${toBase64Url(cipher)}`;
}

export async function unseal<T>(token: string | undefined, secret: string, purpose: string): Promise<T | null> {
  if (!token) return null;
  const [version, ivPart, cipherPart] = token.split(".");
  if (version !== VERSION || !ivPart || !cipherPart) return null;
  try {
    const key = await deriveKey(secret, purpose);
    const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: fromBase64Url(ivPart) }, key, fromBase64Url(cipherPart));
    const json = await transform(new Uint8Array(plain), new DecompressionStream("deflate-raw"));
    return JSON.parse(new TextDecoder().decode(json)) as T;
  } catch {
    return null;
  }
}

export const sealSession = (s: ClinicianSession, secret: string) => seal(s, secret, "session");
export const unsealSession = (t: string | undefined, secret: string) => unseal<ClinicianSession>(t, secret, "session");
export const sealLogin = (s: LoginState, secret: string) => seal(s, secret, "login");
export const unsealLogin = (t: string | undefined, secret: string) => unseal<LoginState>(t, secret, "login");

export function nowSeconds(): number {
  return Math.floor(Date.now() / 1000);
}

/** A session is usable while its refresh token is valid; the access token is renewed on demand. */
export function isSessionAlive(s: ClinicianSession | null): s is ClinicianSession {
  return s !== null && s.refreshExpiresAt > nowSeconds() + 5;
}

export const sessionCookieOptions = {
  httpOnly: true,
  secure: true,
  sameSite: "strict" as const,
  path: "/",
};

/** Lax only for the short-lived login cookie: it must survive the top-level redirect back from Keycloak. */
export const loginCookieOptions = {
  httpOnly: true,
  secure: true,
  sameSite: "lax" as const,
  path: "/",
  maxAge: 600,
};

/** Accepts only same-origin absolute paths. */
export function safeReturnTo(value: string | null | undefined): string {
  if (!value || !value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) return "/";
  if (value.startsWith("/auth/")) return "/";
  return value;
}
