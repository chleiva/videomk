import { describe, expect, it } from "vitest";
import { DEFAULT_PASTE_TO_FILE, DEFAULT_PROMPT_MAX, parseCapabilities, parsePromptCaps } from "./create";

// R407: the prompt limit comes from the server (capabilities.prompt_max_chars); the page's number is only the fallback of an older server.
describe("prompt caps", () => {
  it("reads both numbers from the capabilities", () => {
    expect(parsePromptCaps({ prompt_max_chars: 12000, paste_to_file_chars: 4000 })).toEqual({ prompt_max: 12000, paste_to_file: 4000 });
  });
  it("an older server or a bad value gives nothing (the fallback applies)", () => {
    expect(parsePromptCaps({})).toEqual({});
    expect(parsePromptCaps({ prompt_max_chars: "10000", paste_to_file_chars: -1 })).toEqual({});
    expect(parsePromptCaps(null)).toEqual({});
  });
  it("the fallbacks are 10,000 and 5,000 (the old limit is gone)", () => {
    expect(DEFAULT_PROMPT_MAX).toBe(10000);
    expect(DEFAULT_PASTE_TO_FILE).toBe(5000);
    expect(DEFAULT_PASTE_TO_FILE).toBeLessThan(DEFAULT_PROMPT_MAX);
  });
  it("parseCapabilities carries them", () => {
    const c = parseCapabilities({ aspects: [], resolutions: [], lengths: { min_minutes: 0.25, max_minutes: 12, presets: [1] }, prompt_max_chars: 9000, paste_to_file_chars: 3000 });
    expect(c?.prompt_max).toBe(9000);
    expect(c?.paste_to_file).toBe(3000);
  });
});
