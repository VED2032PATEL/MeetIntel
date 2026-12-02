import { expect, test } from "vitest";
import { score } from "./scoring";
test("quiz scores use the source artifact's answer and exclude flashcards", () => {
  const items = [
    { kind: "quiz", answer: "mass" },
    { kind: "flashcard", answer: "force" },
    { kind: "quiz", answer: "2" },
  ];
  expect(score(items, { 0: "mass", 1: "force", 2: "3" })).toBe(1);
  expect(score(items, {})).toBe(0);
});
