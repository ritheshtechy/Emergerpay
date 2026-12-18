"""Build settings for the app. Set these before a release build (see SECURITY.md).

API_URL
    Your backend's https:// address, e.g. "https://api.example.com".
    Empty: the app works fully offline and the login screen offers only
    "Use without an account".
ALLOW_SERVER_CHANGE
    True only for development builds. In a release build users must not be
    able to point the app at another server (a scammer could talk them into
    sending their login and expenses to a server they control).
"""

API_URL = ""
ALLOW_SERVER_CHANGE = True

# Local development servers that may use plain http (never reachable from the internet).
DEV_HTTP_HOSTS = {"localhost", "127.0.0.1", "10.0.2.2"}
