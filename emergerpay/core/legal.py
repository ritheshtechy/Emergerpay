"""Terms & Conditions and Privacy Policy: one source for the app and the website.

Each document is a list of (heading, paragraphs). A paragraph starting with "• " is a
bullet point. tools/make_legal_pages.py turns these into site/terms.html and
site/privacy.html. When you change them, bump profile.TERMS_VERSION so everyone is
asked to accept again, and update LAST_UPDATED.
"""
from __future__ import annotations

from .. import config

LAST_UPDATED = "24 December 2026"


def _contact() -> str:
    return f"{config.CONTACT_NAME}, email: {config.CONTACT_EMAIL}"


def privacy() -> list[tuple[str, list[str]]]:
    return [
        ("Summary", [
            "EMerger is an expense tracker for Android. Your expenses, payment details and receipt screenshots "
            "stay on your phone. We collect only your name, your email address and simple daily counts: how many "
            "times you open the app, how many expenses you add, and how many times you see or tap an ad.",
            "We never collect your payment amounts, who you paid, UPI IDs, bank details, your UPI PIN or your "
            "receipt screenshots.",
        ]),
        ("Who we are", [
            "EMerger (\"we\", \"us\") makes the EMerger app and the website emergerapp.vercel.app. This policy "
            "explains what personal data we collect, why, and the choices you have, in line with India's Digital "
            "Personal Data Protection Act, 2023 and the Information Technology Act, 2000.",
        ]),
        ("What we collect", [
            "When you create your profile in the app, and while you use it, we collect only:",
            "• Your name and email address, which you type in.",
            "• A 5-digit user code that the app creates for you.",
            "• The date you accepted these terms and this policy, and which version you accepted.",
            "• The app version you use.",
            "• For each day: how many times you opened the app, how many expense entries you added, and how "
            "many times the banner ad and the popup ad were shown to you and tapped by you. These are counts "
            "only.",
        ]),
        ("What we never collect", [
            "• Payment amounts, totals or balances.",
            "• Who you paid, UPI IDs, UPI reference numbers, notes or categories.",
            "• Your receipt screenshots or the text read from them.",
            "• Bank account details, card details, your UPI PIN or passwords.",
            "• Your contacts, SMS messages, location or other files.",
            "EMerger does not make payments and never asks for your UPI PIN.",
        ]),
        ("Data that stays on your phone", [
            "Your expenses (amount, payee, UPI ID, date, UPI reference, category, note), budgets, settings and "
            "receipt screenshots are stored only in EMerger's private storage on your phone. Screenshots are read "
            "on your phone with Google ML Kit, which works offline. Google's ML Kit may send anonymous usage "
            "statistics to Google; it does not send your screenshots or the text read from them.",
            "This data never reaches us. If you lose your phone or uninstall the app, it is gone, so use "
            "Settings → Data → Export to keep a copy.",
        ]),
        ("Why we collect it", [
            "• Name and email: to tell you about new versions and important app updates, and to answer you if "
            "you contact us.",
            "• App opens and entry counts: to understand how much the app is used, so we can improve it.",
            "• Ad counts: to know how many people see and tap the ads, which keep EMerger free. We report "
            "only totals to the advertiser, never your name, email or code.",
            "• User code: to identify your profile without a login or password.",
            "• To stop abuse: when a profile is created, our server keeps a one-way scrambled form (a "
            "hash) of the internet address it came from for one day, to limit scripted sign-ups. It is "
            "not linked to your profile and is deleted after a day.",
            "We do not sell or rent your data, we do not use it to choose which ads you see, and we do not send marketing "
            "emails about other products.",
        ]),
        ("Consent", [
            "We collect this data only with your consent, which you give by ticking \"I accept\" when you create "
            "your profile. You can withdraw your consent at any time by deleting your profile (see Your rights). "
            "Withdrawing consent does not affect anything done before it.",
        ]),
        ("Where it is stored and who can see it", [
            "Your profile and usage counts are stored with Supabase, our cloud database provider, and may be "
            "kept on servers outside India. They are sent over an encrypted (HTTPS) connection. Only the EMerger "
            "team can see them. The app's public access key cannot read or list anyone's data, and each phone "
            "proves it is yours with a secret key that only your phone holds.",
            "We share your data with no one else, except when the law requires us to (for example, a valid order "
            "from a court or government authority).",
        ]),
        ("Ads", [
            "EMerger shows ads for myjobhunter.in. To show them, the app downloads the current ad pictures. "
            "The app counts how many times each ad is shown to you and how many times you tap it (see What we "
            "collect). Nothing about you or your expenses is sent to the advertiser. Tapping an ad opens the website in "
            "your browser, where that website's own policy applies.",
        ]),
        ("How long we keep it", [
            "We keep your profile and usage counts while your profile exists. When you delete your profile, they "
            "are deleted from our database at once. Backups made by our database provider are removed in their "
            "normal backup cycle.",
        ]),
        ("Your rights", [
            "Under the Digital Personal Data Protection Act, 2023 you can:",
            "• See your data: your name, email and user code are in Settings → Profile.",
            "• Correct it: change your name or email in Settings → Profile.",
            "• Erase it: tap Settings → Profile → Delete my profile. This deletes your profile and all your usage "
            "counts from our database. Your expenses on your phone are not affected.",
            "• Withdraw consent, ask questions or complain: contact our Grievance Officer (below).",
            "• Nominate someone to use these rights for you if you die or cannot act, by writing to us.",
            "If you are not satisfied with our answer, you may complain to the Data Protection Board of India.",
        ]),
        ("Security", [
            "We use encrypted connections, access rules that keep each person's data private, and store only a "
            "fingerprint (hash) of your phone's secret key. You can also lock the app with a PIN or fingerprint. "
            "No system is perfectly secure; if a breach affects your data, we will tell you and the authorities "
            "as the law requires.",
        ]),
        ("Children", [
            "EMerger is meant for adults. If you are under 18, use it only with the consent of your parent or "
            "guardian.",
        ]),
        ("Changes to this policy", [
            "If we change this policy, we will update the date below and the app will ask you to read and accept "
            "the new version before you continue.",
        ]),
        ("Grievance Officer and contact", [
            f"For questions, data requests or complaints: {_contact()}. We will acknowledge your message within "
            "7 days and resolve it within 30 days.",
            f"Last updated: {LAST_UPDATED}.",
        ]),
    ]


def terms() -> list[tuple[str, list[str]]]:
    return [
        ("Agreement", [
            "These Terms & Conditions are an agreement between you and EMerger (\"we\", \"us\") for the use of "
            "the EMerger app and website. By ticking \"I accept\" when you create your profile, or by using "
            "the app, you agree to these terms and to our Privacy Policy. If you do not agree, please do not use "
            "EMerger.",
        ]),
        ("What EMerger does", [
            "EMerger helps you keep track of your own expenses. You can add UPI payments by sharing or uploading "
            "a payment receipt screenshot, add cash expenses, give them categories, set budgets and see "
            "summaries.",
            "EMerger is not a bank, a payment app or a financial adviser. It does not make, receive or verify "
            "payments, and it never asks for your UPI PIN or bank details. Nothing in the app is financial, tax "
            "or legal advice.",
        ]),
        ("Your profile", [
            "To use EMerger you create a profile with your name and email address; there is no password. You "
            "agree to give your real name and an email address you use, and to keep them up to date in Settings "
            "→ Profile. You may have one profile per phone. Your 5-digit user code identifies you if you contact "
            "us.",
        ]),
        ("Licence", [
            "EMerger is free. We give you a personal, non-exclusive, non-transferable right to install and use "
            "the app on your own devices for your personal or small-business expense tracking. The app, its "
            "design, name and content belong to EMerger.",
        ]),
        ("Fair use", [
            "You agree not to:",
            "• use EMerger for anything unlawful, or to record other people's payments without their permission;",
            "• try to get into our systems, other people's data, or create profiles with scripts or bots;",
            "• copy, change, resell or redistribute the app, or remove its notices;",
            "• interfere with the app's ads or the services it uses.",
        ]),
        ("Accuracy of receipt reading", [
            "Receipt reading is automatic and can make mistakes (for example in the amount, date or time). The "
            "app always shows you the details before saving; please check them. You are responsible for the "
            "expenses you save and for any decision you make using them.",
        ]),
        ("Your data and backups", [
            "Your expenses and screenshots are stored only on your phone, so you are responsible for keeping a "
            "copy (Settings → Data → Export). We cannot recover them if your phone is lost, reset or the app is "
            "uninstalled. How we handle your profile data is explained in the Privacy Policy.",
        ]),
        ("Ads and other websites", [
            "EMerger shows ads for myjobhunter.in. Links and ads may take you to other websites; we are not "
            "responsible for their content, offers or policies.",
        ]),
        ("Updates", [
            "We may release new versions, change features or stop parts of the service. The app may tell you "
            "when an update is available, and a very old version may need updating before it can be used. "
            "Updates are downloaded from our website or GitHub page and installed by you.",
        ]),
        ("No warranty", [
            "EMerger is provided \"as is\" and \"as available\". To the extent the law allows, we make no "
            "promise that it will be error-free, always available or suitable for a particular purpose.",
        ]),
        ("Limitation of liability", [
            "To the extent the law allows, EMerger is not liable for any indirect or consequential loss, or for "
            "loss of data, money or profit, arising from the use of the app, including mistakes in receipt "
            "reading. Nothing in these terms limits rights you have under the Consumer Protection Act, 2019 or "
            "other laws that cannot be excluded.",
        ]),
        ("Ending the agreement", [
            "You can stop at any time: delete your profile in Settings → Profile and uninstall the app. We may "
            "suspend or delete a profile that breaks these terms (for example one created by a script).",
        ]),
        ("Changes to these terms", [
            "We may change these terms. When we do, we will update the date below and the app will ask you to "
            "accept the new terms before you continue. If you do not accept them, you can delete your profile "
            "and stop using EMerger.",
        ]),
        ("Governing law", [
            "These terms are governed by the laws of India. Any dispute will be handled by the courts of India "
            "that have jurisdiction, after we have first tried to resolve it with you through our Grievance "
            "Officer.",
        ]),
        ("Contact and grievances", [
            f"Questions or complaints about the app or these terms: {_contact()}. We will acknowledge your "
            "message within 7 days and resolve it within 30 days.",
            f"Last updated: {LAST_UPDATED}.",
        ]),
    ]
