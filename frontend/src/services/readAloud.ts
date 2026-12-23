// UNVERIFIED. Read-aloud that ONLY uses voices installed on this device. Never falls back to a network voice.
export function offlineVoices(langPrefix: string): SpeechSynthesisVoice[] {
  if (typeof speechSynthesis === "undefined") return [];
  return speechSynthesis.getVoices().filter((v) => v.localService && v.lang.toLowerCase().startsWith(langPrefix.toLowerCase()));
}

export function speak(text: string, langPrefix: string): { ok: boolean; reason?: string } {
  const voice = offlineVoices(langPrefix)[0];
  if (!voice) return { ok: false, reason: "No offline voice is installed for this language. Install one in your device settings." };
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.voice = voice; u.lang = voice.lang;
  speechSynthesis.speak(u);
  return { ok: true };
}

export const stopSpeaking = () => { if (typeof speechSynthesis !== "undefined") speechSynthesis.cancel(); };
