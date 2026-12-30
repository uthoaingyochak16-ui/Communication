const normalize = (key) => String(key || "").toLowerCase().replace(/[^a-z0-9]+/g, "_");

const PERSONAL_ORDER = [
  ["full_name", "name"],
  ["mobile", "phone", "phone_number"],
  ["email"],
  ["date_of_birth", "dob", "birth_date"],
  ["age"],
  ["gender", "sex"],
  ["profession", "occupation"],
  ["location", "address", "present_address"],
  ["customer_problem", "problem", "remarks_problem"],
  ["executive_remarks", "remarks"],
];

const FOLLOWUP_ORDER = [
  ["follow_up_date", "followup_date", "next_following_date", "next_followup_date", "due_date"],
  ["follow_up_note", "followup_note", "follow_up_reason", "followup_reason", "reason"],
];

function rank(key, groups) {
  const normalized = normalize(key);
  const index = groups.findIndex((aliases) => aliases.some((alias) => normalized === alias || normalized.includes(alias)));
  return index < 0 ? Number.MAX_SAFE_INTEGER : index;
}

export function arrangeDataEntries(data = {}) {
  const entries = Object.entries(data).filter(([, value]) => value !== "" && value != null);
  const personal = [];
  const followup = [];
  const other = [];

  entries.forEach((entry, originalIndex) => {
    const [key] = entry;
    const personalRank = rank(key, PERSONAL_ORDER);
    const followupRank = rank(key, FOLLOWUP_ORDER);
    const item = { entry, originalIndex };
    if (personalRank !== Number.MAX_SAFE_INTEGER) personal.push({ ...item, rank: personalRank });
    else if (followupRank !== Number.MAX_SAFE_INTEGER) followup.push({ ...item, rank: followupRank });
    else other.push(item);
  });

  personal.sort((a, b) => a.rank - b.rank || a.originalIndex - b.originalIndex);
  followup.sort((a, b) => a.rank - b.rank || a.originalIndex - b.originalIndex);
  return {
    personal: personal.map((item) => item.entry),
    followup: followup.map((item) => item.entry),
    other: other.map((item) => item.entry),
  };
}

export function arrangeDataKeys(keys = []) {
  const marker = Object.fromEntries(keys.map((key, index) => [key, index]));
  const arranged = arrangeDataEntries(marker);
  return [...arranged.personal, ...arranged.followup, ...arranged.other].map(([key]) => key);
}

// Same field under different keys ("Name" / "full_name", "Phone" / "mobile" …):
// one canonical id per field, matched exactly (so "father_name" ≠ "name").
const CANONICAL = [
  ["full_name", "name"],
  ["mobile", "phone", "phone_number", "mobile_number"],
  ["email", "email_address"],
  ["date_of_birth", "dob", "birth_date"],
  ["age"],
  ["gender", "sex"],
  ["profession", "occupation"],
  ["location", "address", "present_address", "present_location"],
  ["stage"],
];

function canonicalKey(key) {
  const normalized = normalize(key).replace(/^_+|_+$/g, "");
  const group = CANONICAL.find((aliases) => aliases.includes(normalized));
  // a Bangla name normalizes to "": the name itself, else every Bangla field but the first was dropped (bug 23 Dec 2026)
  return group ? group[0] : normalized || String(key).trim();
}

import { dhakaDateParts } from "./format.js";

/** Keep the first occurrence of every field; empty values never win over filled ones. */
export function dedupeEntries(data = {}) {
  const seen = new Map();
  Object.entries(data).forEach(([key, value]) => {
    if (value === "" || value == null || key === "manual_field_labels") return;
    const id = canonicalKey(key);
    if (!seen.has(id)) seen.set(id, [key, value]);
  });
  return Object.fromEntries(seen.values());
}

/** Whole years since the date of birth, or "" when it can't be read. */
export function ageFromDob(value) {
  if (!value) return "";
  const dob = dhakaDateParts(value);
  const now = dhakaDateParts(new Date());
  if (!dob || !now) return "";
  let age = now.year - dob.year;
  if (now.month < dob.month || (now.month === dob.month && now.day < dob.day)) age -= 1;
  return age >= 0 && age < 130 ? age : "";
}
