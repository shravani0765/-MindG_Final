import { describe, expect, it } from "vitest";

import { breathGroups, conditionForSpeech, speakingRate } from "./prosody";

describe("conditionForSpeech", () => {
  it("reads numbers, units and names the way a person would say them", () => {
    expect(conditionForSpeech("Try 432Hz for 5 minutes")).toBe("Try four thirty two hertz for 5 minutes.");
    expect(conditionForSpeech("About 80% of it")).toBe("About 80 percent of it.");
    expect(conditionForSpeech("Call Tele-MANAS on 14416")).toBe("Call Tele Manas on 14416.");
    expect(conditionForSpeech("MindGuard is here")).toBe("Mind Guard is here.");
  });

  it("keeps hyphenated words and ranges but pauses at spaced dashes", () => {
    expect(conditionForSpeech("Do 4-6 breathing")).toBe("Do 4-6 breathing.");
    expect(conditionForSpeech("Walk for 5–10 minutes")).toBe("Walk for 5 to 10 minutes.");
    expect(conditionForSpeech("You carried it alone — what would help?")).toBe("You carried it alone, what would help?");
  });

  it("drops markdown, keeps link text, and adds breath before connectives", () => {
    expect(conditionForSpeech("See [support numbers](https://x.y) **now**")).toBe("See support numbers now.");
    expect(conditionForSpeech("It helps because you slow down")).toBe("It helps, because you slow down.");
    expect(conditionForSpeech("Wait... then breathe")).toBe("Wait, ... then breathe.");
  });

  it("handles empty input", () => {
    expect(conditionForSpeech("   ")).toBe("");
    expect(breathGroups("")).toEqual([]);
  });
});

describe("breathGroups", () => {
  it("packs whole sentences up to the limit, never splitting one", () => {
    const text = "One short sentence. Another short one. " + "A".repeat(170) + " end.";
    const groups = breathGroups(text, 180);
    expect(groups[0]).toBe("One short sentence. Another short one.");
    expect(groups).toHaveLength(2);
    expect(groups.join(" ")).toBe(conditionForSpeech(text));
  });

  it("never breaks decimals, abbreviations or web addresses at a group boundary", () => {
    const filler = "B".repeat(170);
    for (const tricky of ["Rest for 2.5 minutes.", "Try something small, e.g. a walk.", "Visit telemanas.mohfw.gov.in today."]) {
      const groups = breathGroups(`${filler}. ${tricky}`, 180);
      expect(groups.join(" ")).toBe(conditionForSpeech(`${filler}. ${tricky}`));
      expect(groups.at(-1)).toBe(tricky);
    }
    expect(breathGroups("Rest for 2.5 minutes. Then stand.", 20)).toEqual(["Rest for 2.5 minutes.", "Then stand."]);
  });

  it("keeps a trailing fragment without punctuation", () => {
    expect(breathGroups("Hello there")).toEqual(["Hello there."]);
  });
});

describe("speakingRate", () => {
  it("is a little slower than normal, slower still for heavy feelings, and clamped", () => {
    expect(speakingRate(null)).toBe(0.93);
    expect(speakingRate("happy")).toBe(0.96);
    expect(speakingRate("anxious")).toBe(0.87);
    for (const e of ["happy", "sad", "angry", "anxious", "stressed", "normal"] as const) {
      expect(speakingRate(e)).toBeGreaterThanOrEqual(0.7);
      expect(speakingRate(e)).toBeLessThanOrEqual(1.15);
    }
  });
});
