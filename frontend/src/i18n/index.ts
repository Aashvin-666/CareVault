export type Lang = "en" | "ml";
const dict = {
  en: { dashboard: "Home", library: "Documents", upload: "Add", privacy: "Privacy", settings: "Settings",
        morning: "Morning", noon: "Noon", night: "Night", bedtime: "Bedtime",
        signIn: "Unlock", setup: "Create local account", logout: "Lock" },
  ml: { dashboard: "ഹോം", library: "രേഖകൾ", upload: "ചേർക്കുക", privacy: "സ്വകാര്യത", settings: "ക്രമീകരണങ്ങൾ",
        morning: "രാവിലെ", noon: "ഉച്ച", night: "രാത്രി", bedtime: "ഉറങ്ങുന്നതിന് മുമ്പ്",
        signIn: "തുറക്കുക", setup: "പ്രാദേശിക അക്കൗണ്ട് സൃഷ്ടിക്കുക", logout: "ലോക്ക്" },
} as const;
export type Key = keyof typeof dict.en;
export const t = (lang: Lang, k: Key): string => dict[lang][k];
