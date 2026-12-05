import { describe, expect, it } from "vitest";
import { messages } from "./i18n";

describe("i18n", () => {
  it("keeps the same keys in Spanish and English", () => {
    expect(Object.keys(messages.es).sort()).toEqual(Object.keys(messages.en).sort());
  });
});
