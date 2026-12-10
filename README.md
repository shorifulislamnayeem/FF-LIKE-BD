# FREE FIRE LIKE SYSTEM — README

## অটোমেটিক টোকেন চেকিং

- সিস্টেমটি প্রতি **৩০ মিনিট পরপর** সংরক্ষিত FREE FIRE LIKE API TOKEN স্বয়ংক্রিয়ভাবে চেক করবে।
- টোকেন চেকিং দ্রুত ও নির্ভরযোগ্যভাবে সম্পন্ন করার জন্য ASYNCHRONOUS/BACKGROUND PROCESSING ব্যবহার করা হবে।
- প্রতিটি টোকেনের স্ট্যাটাস, শেষ চেকের সময় এবং ERROR LOG সংরক্ষণ করা হবে।
- API RATE LIMIT মেনে চলতে হবে; অতিরিক্ত REQUEST পাঠানো যাবে না।

## EXPIRED / DEAD TOKEN MANAGEMENT

- কোনো টোকেন INVALID, EXPIRED বা PERMANENTLY UNUSABLE হলে সেটিকে `DEAD` হিসেবে চিহ্নিত করতে হবে।
- `DEAD` টোকেনের সঙ্গে যুক্ত শুধু সিস্টেমের নিজস্ব DATABASE RECORD স্বয়ংক্রিয়ভাবে মুছে ফেলা যাবে—প্রয়োজনে আগে BACKUP রাখতে হবে।
- FREE FIRE-এর আসল GAME ACCOUNT কখনো স্বয়ংক্রিয়ভাবে DELETE করা হবে না।
- সাময়িক NETWORK/API ERROR হলে ACCOUNT বা TOKEN DELETE না করে পরে আবার CHECK করতে হবে।

## PERFORMANCE & SAFETY

- একসঙ্গে সীমিত সংখ্যক REQUEST চালিয়ে SERVER OVERLOAD এড়াতে হবে।
- প্রতিটি CHECK-এর ফলাফল LOG করতে হবে।
- ভুলবশত RECORD DELETE হওয়া ঠেকাতে DATABASE BACKUP এবং নিরাপদ DELETION POLICY রাখতে হবে।
- কেবল অনুমোদিত API ও নিজের পরিচালিত DATABASE ব্যবহার করতে হবে।
