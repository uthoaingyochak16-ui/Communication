export const USERNAME_RULES = "শুধু ইংরেজি অক্ষর (a–z), সংখ্যা (0–9), ডট (.), আন্ডারস্কোর (_) ও হাইফেন (-) ব্যবহার করুন। স্পেস, বাংলা অক্ষর বা অন্য চিহ্ন ব্যবহার করা যাবে না।";
export const normalizeUsername = (value) => String(value || "").trim().toLowerCase();
export const validUsername = (value) => /^[a-z0-9._-]+$/.test(normalizeUsername(value));

// A readable suggestion from either an English or Bengali name. Availability
// is still checked by the server when the person submits the form.
export function suggestUsername(value) {
  const consonants = { ক: "k", খ: "kh", গ: "g", ঘ: "gh", ঙ: "ng", চ: "ch", ছ: "chh", জ: "j", ঝ: "jh", ঞ: "n", ট: "t", ঠ: "th", ড: "d", ঢ: "dh", ণ: "n", ত: "t", থ: "th", দ: "d", ধ: "dh", ন: "n", প: "p", ফ: "f", ব: "b", ভ: "bh", ম: "m", য: "j", র: "r", ল: "l", শ: "sh", ষ: "sh", স: "s", হ: "h", ড়: "r", ঢ়: "rh", য়: "y", ৎ: "t" };
  const vowels = { "অ": "a", "আ": "a", "ই": "i", "ঈ": "i", "উ": "u", "ঊ": "u", "ঋ": "ri", "এ": "e", "ঐ": "oi", "ও": "o", "ঔ": "ou", "া": "a", "ি": "i", "ী": "i", "ু": "u", "ূ": "u", "ৃ": "ri", "ে": "e", "ৈ": "oi", "ো": "o", "ৌ": "ou", "ং": "ng", "ঁ": "", "ঃ": "", "্": "" };
  const chars = [...normalizeUsername(value)];
  let result = "";
  chars.forEach((char, i) => {
    if (consonants[char]) {
      result += consonants[char];
      if (consonants[chars[i + 1]]) result += "a";
    } else if (Object.hasOwn(vowels, char)) result += vowels[char];
    else if (/[০-৯]/.test(char)) result += String(char.charCodeAt(0) - 0x09e6);
    else result += char;
  });
  return result.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9._-]+/g, "_").replace(/[._-]{2,}/g, "_").replace(/^[._-]+|[._-]+$/g, "") || "new_user";
}
