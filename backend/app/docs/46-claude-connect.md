---
title: Claude সংযোগ
section: AI
order: 46
route: /admin/settings?open=claude
perm: claude.connect
keywords: claude code, claude chat, claude desktop, claude connect, claude mcp, claude diye ai shekhano, claude diye assistant ke shekhabo, claude diye assistant update, claude diye social agent, ক্লড, claude সংযোগ
summary: Claude Desktop বা Claude Code-কে নিজের অ্যাকাউন্টে যুক্ত করা, আর Claude দিয়ে সহকারী ও Social Agent-কে শেখানো
---
# Claude সংযোগ

## Claude Code বা Claude Desktop যুক্ত করা, আর Claude দিয়ে সহকারী ও Social Agent-কে শেখানো (২৮ ডিসেম্বর ২০২৬)
**কোথায়:** সেটিংস → External Database Access → **Claude AI সংযোগ** (claude.connect)। শেখাতে আরও লাগে ai_chat.teach; নিয়ম, ধরন ও টুলের জন্য knowledge.approve।
1. "Claude পরিবর্তনও করতে পারবে" টিক দিয়ে **সংযোগ তৈরি করুন**। টোকেন একবারই দেখা যায়।
2. **Claude Code:** পাতায় দেখানো `claude mcp add …` কমান্ড টার্মিনালে একবার চালান। **Claude Desktop:** পাতার ধাপ ২–৪ (কনফিগ ফাইল, Node.js লাগে)।
3. Claude-কে সাধারণ কথায় বলুন: "Social Agent কোথায় ভুল করছে দেখো", "সহকারীকে শেখাও …", "ফি জিজ্ঞেস করলে Social Agent কী বলে পরীক্ষা করো"।
- Claude পারে: কী শেখানো আছে দেখা, ইনবক্সে AI কোথায় পারেনি পড়া (ফোন ও ইমেইল ঢাকা), দুই AI-কে প্রশ্ন করে উত্তর দেখা (মডেলের খরচ হয়, কাউকে পাঠায় না), নিয়ম / তথ্য / স্কিল / ধরন / টুলের কার্ড বানানো, মোছা ও ফেরানোর কার্ড।
- **কার্ড নিশ্চিত না হওয়া পর্যন্ত কিছু বদলায় না।** Claude আগে লেখাটি দেখায়, আপনি হ্যাঁ বললে নিশ্চিত করে। মেসেজ পাঠানো বা অতিথির তথ্য বদলের কার্ড Claude নিশ্চিত করতে পারে না, সেগুলো শুধু অ্যাপে।
- কাজের তালিকা একই পাতার নিচে। সংযোগ বাতিল করলে সাথে সাথে বন্ধ।
- **সীমা:** claude.ai ওয়েবসাইট বা মোবাইল অ্যাপ থেকে সরাসরি যুক্ত করা যায় না। অ্যাপের পাবলিক লিংক বদলালে Claude-এ নতুন লিংক দিয়ে আবার যোগ করতে হয়; একই কম্পিউটারে হলে localhost ঠিকানা বদলায় না।
