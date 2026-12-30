---
title: রিমাইন্ডার ও অটোমেশন
section: সেটিংস
order: 20
route: /admin/settings?open=reminders
perm:
keywords: reminder, reminders, রিমাইন্ডার, reminder kivabe set korbo, রিমাইন্ডার কীভাবে সেট করব, মনে করানো, hermes reminder, /remind, cron, schedule, প্রতিদিন, weekly, সাপ্তাহিক, weekday, সপ্তাহ পরপর, automation, অটোমেশন, condition trigger, event trigger, করণীয় সম্পন্ন, task completed, task due, নতুন অতিথি, guest created, registration created, stage changed, bell notification, internal task, team chat, চালু বন্ধ, toggle
summary: Hermes-এর reminder schedule, event condition এবং internal action তৈরি ও পরিচালনা
---
# রিমাইন্ডার ও অটোমেশন

**কোথায়:** **Settings → রিমাইন্ডার ও অটোমেশন** (`/admin/settings?open=reminders`)। প্রত্যেকে নিজের reminder তৈরি ও পরিচালনা করতে পারেন। Group Admin নিজের পরিচালিত group-এর জন্য; Super Admin যেকোনো group-এর জন্য rule তৈরি, বদল বা বন্ধ করতে পারেন।
দৈনিক রিপোর্ট পরিচালনার permission-সহ staff **Settings → দৈনিক রিপোর্ট** থেকেও **রিমাইন্ডার ও অটোমেশন খুলুন** বাটনে সরাসরি এই পাতায় যেতে পারেন।

## Reminder তৈরি
1. **নতুন rule** চাপুন, নাম দিন।
2. নিজের জন্য রাখুন, অথবা অনুমোদিত group বেছে নিন; group rule-এ ওই group-এর সক্রিয় কর্মীদের recipient হিসেবে বাছুন।
3. Trigger বাছুন:
   - **সময়সূচি:** একবারের তারিখ-সময়, প্রতিদিনের সময়, অথবা সাপ্তাহিক নির্দিষ্ট weekday। সাপ্তাহিক rule প্রতি ১–৫২ সপ্তাহে পুনরাবৃত্তি করা যায়।
   - **Condition / event:** করণীয় সম্পন্ন / due, নতুন guest বা registration, অথবা guest stage বদলালে। Stage condition-এ নির্দিষ্ট stage দেওয়া ঐচ্ছিক।
4. Action বাছুন: নির্বাচিত কর্মীকে bell notification, তাদের জন্য internal task, অথবা internal direct chat message।
5. প্রাপক ও message/task তথ্য দিয়ে **সংরক্ষণ** চাপুন। Rule-এর checkbox দিয়ে চালু বা বন্ধ করুন; **বদলান** দিয়ে schedule, condition, action বা recipient সম্পাদনা করুন।

## Hermes দিয়ে
Hermes chat-এ `/remind` লিখে প্রথমে preview দেখুন, তারপর **হ্যাঁ, সেভ করুন** চাপুন:
- `/remind কাল সকাল ১০টা | মিটিংয়ের রিপোর্ট`
- `/remind প্রতিদিন সকাল ১০টা | রিপোর্ট জমা দিন`
- `/remind প্রতি সপ্তাহে সোম,বৃহস্পতি সকাল ১০টা | ফলোআপ তালিকা দেখুন`
- `/remind task_completed | task সম্পন্ন হওয়ার পর চেক করুন`

Hermes command-এ reminder আপনার নিজের bell notification-এ যায়। Group recipients, action type, event condition-এর edit/toggle Settings-এ করা যায়। পুরনো one-time `/remind তারিখ-সময় | নোট` command-ও কাজ করে।

## Hermes ও AI চ্যাট উইজেট
Hermes ও AI চ্যাট উইজেট—দুটিই এই guide থেকে reminder-এর schedule, condition, action এবং ধাপ বুঝিয়ে দিতে পারে।
- নিজের জন্য রিমাইন্ডার কীভাবে সেট করবেন: **চ্যাট → Hermes** বা **AI চ্যাট উইজেট**-এ `/remind কাল সকাল ১০টা | নোট` লিখুন; preview দেখে **হ্যাঁ, সেভ করুন** চাপুন। Confirm না করা পর্যন্ত reminder তৈরি হয় না।
- Group-এর recipient, internal task/chat action, event condition বা rule বদলাতে: **Settings → রিমাইন্ডার ও অটোমেশন** খুলুন।
- Widget-এর reminder ব্যক্তিগত notification-এর জন্য; group recipient, internal task/chat action বা rule edit/toggle Settings-এ করুন।

## সীমা ও নিরাপত্তা
- Schedule প্রতি মিনিটে পরীক্ষা হয়; server time Bangladesh time। একই schedule occurrence বা event একাধিক worker-এ duplicate action চালায় না।
- Group Admin শুধু নিজের managed group-এর member-দের recipient করতে পারেন; personal event condition কেবল নিজের ঘটানো event-এ চলে। Task due condition নিজের assigned task-এ সীমিত।
- Internal chat action শুধু `chat.use` permission-সহ sender ও recipient-এর জন্য চলে।
- Automation guest-কে email, SMS, Messenger, Instagram বা WhatsApp পাঠায় না। Workflow, arbitrary code বা বাইরের API action চালায় না।
- Event trigger শুধু নির্বাচিত তালিকার event-এ চলে; arbitrary condition/script দেওয়া যায় না। Rule বন্ধ করলে পরের trigger আর চলবে না।
