import { describe, expect, it } from "vitest";
import { t } from "../src/i18n";

describe("i18n", () => {
  it("has en and ml labels for timing badges", () => {
    for (const k of ["morning", "noon", "night", "bedtime"] as const) {
      expect(t("en", k)).toBeTruthy();
      expect(t("ml", k)).toBeTruthy();
    }
  });
});
