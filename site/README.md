# EMerger website (one page)

Everything here is a plain static site: upload the folder as it is.

```
index.html          the page (features, how to use, screenshots, download, FAQ, privacy)
images/             screenshots, link-preview image, icons
downloads/          put the APK here, named EMerger.apk
favicon.ico  robots.txt  sitemap.xml  site.webmanifest
```

## Before publishing: replace these

| What | Where | Now |
|---|---|---|
| Your domain | index.html, robots.txt, sitemap.xml | `https://emerger.in` |
| Contact email | index.html (Privacy → Contact) | `hello@emerger.in` |
| APK file | `downloads/EMerger.apk` | (empty) |
| Version / size | index.html (3 places), JSON-LD `softwareVersion`, `fileSize` | 0.7.2 · about 70 MB |

Search for `emerger.in` and `0.7.2` to find them all.

## Publish (free)

1. **Netlify:** app.netlify.com → Add new site → Deploy manually → drag the `site` folder. Then Domain settings → add your domain.
2. **Cloudflare Pages** works the same way, but files must be under 25 MB, so host the APK elsewhere (e.g. GitHub Releases) and change the two download links.

## After publishing (SEO)

1. Google Search Console → add your domain → submit `https://YOUR-DOMAIN/sitemap.xml`.
2. Bing Webmaster Tools → import from Search Console.
3. Check the page in Google's Rich Results Test and PageSpeed Insights.

## Updating the screenshots

`xvfb-run -a python tools/site_screenshots.py site/images` takes fresh screenshots from the app with sample data.
