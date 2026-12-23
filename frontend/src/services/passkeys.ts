// UNVERIFIED helpers for the passkey routes. Not mounted in any page yet.
const b64uToBuf = (s: string): ArrayBuffer => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(s.length / 4) * 4, "=")), (c) => c.charCodeAt(0)).buffer as ArrayBuffer;
const bufToB64u = (b: ArrayBuffer) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

export const passkeysSupported = () => typeof window !== "undefined" && !!window.PublicKeyCredential;

export async function registerPasskey(api: <T>(p: string, o?: RequestInit) => Promise<T>, label = "Passkey") {
  const o: any = await api("/auth/passkeys/register/begin", { method: "POST" });
  const cred = (await navigator.credentials.create({ publicKey: {
    ...o, challenge: b64uToBuf(o.challenge), user: { ...o.user, id: b64uToBuf(o.user.id) },
    excludeCredentials: o.excludeCredentials.map((c: any) => ({ ...c, id: b64uToBuf(c.id) })) } })) as PublicKeyCredential;
  const r = cred.response as AuthenticatorAttestationResponse;
  return api("/auth/passkeys/register/finish", { method: "POST", body: JSON.stringify({
    attestation_object: bufToB64u(r.attestationObject), client_data_json: bufToB64u(r.clientDataJSON), label }) });
}

export async function loginWithPasskey(api: <T>(p: string, o?: RequestInit) => Promise<T>, username: string) {
  const o: any = await api("/auth/passkeys/login/begin", { method: "POST", body: JSON.stringify({ username }) });
  const cred = (await navigator.credentials.get({ publicKey: {
    challenge: b64uToBuf(o.challenge), rpId: o.rpId, userVerification: "required", timeout: o.timeout,
    allowCredentials: o.allowCredentials.map((c: any) => ({ ...c, id: b64uToBuf(c.id) })) } })) as PublicKeyCredential;
  const r = cred.response as AuthenticatorAssertionResponse;
  return api("/auth/passkeys/login/finish", { method: "POST", body: JSON.stringify({
    username, credential_id: bufToB64u(cred.rawId), client_data_json: bufToB64u(r.clientDataJSON),
    authenticator_data: bufToB64u(r.authenticatorData), signature: bufToB64u(r.signature) }) });
}
