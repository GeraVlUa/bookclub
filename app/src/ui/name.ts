/**
 * A person's name as the interface shows it: first and last, trimmed, joined — never a display
 * name of its own, because people have `first_name` / `last_name` and nothing else.
 */
export function personName(...parts: (string | null | undefined)[]): string {
  return parts
    .map((part) => (part ?? "").trim())
    .filter((part) => part !== "")
    .join(" ");
}
