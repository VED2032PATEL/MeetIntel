export function score(
  items: { kind: string; answer: string }[],
  answers: Record<number, string>,
) {
  return items.reduce(
    (n, item, index) =>
      n + Number(item.kind === "quiz" && answers[index] === item.answer),
    0,
  );
}
