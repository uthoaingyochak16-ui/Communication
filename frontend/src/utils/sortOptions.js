// The same four sort choices on every list ("সাজান").
//   name: the value for alphabetical order · date: the value for old / new
export function sortChoices({ name = "name", date = "date" } = {}) {
  return [
    { value: `${date}:desc`, label: "নতুন আগে" },
    { value: `${date}:asc`, label: "পুরোনো আগে" },
    { value: `${name}:asc`, label: "A to Z" },
    { value: `${name}:desc`, label: "Z to A" },
  ];
}
