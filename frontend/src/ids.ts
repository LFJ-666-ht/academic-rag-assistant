/**
 * RFC 4122 v4 ids generated from `crypto.getRandomValues`.
 *
 * `crypto.randomUUID` only exists in secure contexts, so it is undefined when the
 * app is served over plain HTTP (the demo server). This helper works everywhere
 * the Web Crypto API exists, which keeps upload, translate and image jobs usable
 * on an http:// origin.
 */
export function requestId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = [...bytes].map((n) => n.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}