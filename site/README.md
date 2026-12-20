# EMerger website (one page, for Vercel)

A plain static site: no build step. Full step-by-step setup: see `SETUP.md` in the repository root.

```
index.html       the page (features, how to use, screenshots, download, FAQ, privacy)
app.js           fills in the latest version / size / download link from Supabase
config.js        your Supabase project address + PUBLIC key (empty = use the values in index.html)
vercel.json      security headers and caching for Vercel
images/          screenshots, link-preview image, icons
favicon.ico  robots.txt  sitemap.xml  site.webmanifest
```

## Deploy on Vercel

vercel.com → Add New → Project → import the GitHub repository → **Root Directory: `site`** →
Framework Preset: **Other** → Deploy.

## Replace before going live

| What | Where | Now |
|---|---|---|
| Website address | index.html, robots.txt, sitemap.xml | `https://emergerapp.vercel.app` |
| Contact email | emergerpay/config.py (CONTACT_EMAIL), index.html, contact.html; then run tools/make_legal_pages.py | `emergerapps@gmail.com` |
| Supabase project + public key | config.js | set (qsimrljbigsnpmmmyyiu) |

The APK itself is downloaded from GitHub Releases
(`https://github.com/ritheshtechy/Emergerpay/releases/latest/download/EMerger.apk`), or from whatever
`apk_url` you set in Supabase.

## Screenshots

`xvfb-run -a python tools/site_screenshots.py site/images` takes fresh ones from the app with sample data.
