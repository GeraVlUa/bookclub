const segmenter = new Intl.Segmenter(undefined, { granularity: "grapheme" });

/** The first user-perceived character, so an emoji or a combined mark is never cut in half. */
export function initial(name: string): string {
  return segmenter.segment(name)[Symbol.iterator]().next().value?.segment ?? "";
}
