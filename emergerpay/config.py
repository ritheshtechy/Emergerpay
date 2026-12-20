"""Build settings for the app. Set these before a release build (see SECURITY.md and SETUP.md).

API_URL
    Your backend's https:// address, e.g. "https://api.example.com".
    Empty: the app works fully offline (the current app has no login).
ALLOW_SERVER_CHANGE
    True only for development builds. In a release build users must not be
    able to point the app at another server (a scammer could talk them into
    sending their data to a server they control).
SUPABASE_URL / SUPABASE_KEY
    Your Supabase project's address ("https://<project-id>.supabase.co") and its
    PUBLIC key (Settings → API Keys: the "publishable" key, or the legacy "anon"
    key). This key is meant to be public: with supabase/setup.sql it can only
    READ the ads and the latest-version row. Never put the "secret" or
    "service_role" key here.
    Empty: ads come from myjobhunter.in / the built-in pictures and there are
    no update notices.
"""

API_URL = ""
ALLOW_SERVER_CHANGE = True

# Local development servers that may use plain http (never reachable from the internet).
DEV_HTTP_HOSTS = {"localhost", "127.0.0.1", "10.0.2.2"}

SUPABASE_URL = "https://qsimrljbigsnpmmmyyiu.supabase.co"
SUPABASE_KEY = "sb_publishable_oouubaWUGON5BTlWL0H3WQ_D7uVcndR"  # public, read-only key (see above)

# Shown in the Terms & Conditions and Privacy Policy (app and website) as the contact
# for questions, data requests and complaints (grievances). Change both before a release.
CONTACT_NAME = "EMerger Support"
CONTACT_EMAIL = "YOUR-EMAIL@example.com"
