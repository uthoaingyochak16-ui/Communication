export function messageStatus(message, scope = "direct") {
  if (message.sending) return { symbol: "◷", label: "পাঠানো হচ্ছে…", seen: false };
  if (scope === "group") {
    const receipts = Object.values(message.receipts || {});
    const delivered = receipts.filter(r => r.delivered_at || r.read_at).length;
    const seen = receipts.filter(r => r.read_at).length;
    if (!receipts.length) return { symbol: "✓", label: "Server-এ পাঠানো হয়েছে", seen: false };
    return { symbol: delivered ? "✓✓" : "✓", label: `${delivered}/${receipts.length} পেয়েছেন · ${seen}/${receipts.length} দেখেছেন`, seen: seen === receipts.length };
  }
  if (message.read_at) return { symbol: "✓✓", label: "দেখেছেন", seen: true };
  if (message.delivered_at) return { symbol: "✓✓", label: "পৌঁছেছে", seen: false };
  return { symbol: "✓", label: "Server-এ পাঠানো হয়েছে", seen: false };
}
