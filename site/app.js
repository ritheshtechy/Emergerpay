// Shows the latest version, size and download link from Supabase (table app_release).
// Without Supabase settings, or offline, the page keeps the values written in index.html.
(function () {
  var cfg = window.EMERGER || {};
  if (!cfg.supabaseUrl || !cfg.supabaseKey) return;
  if (!/^https:\/\/[a-z0-9.-]+$/i.test(cfg.supabaseUrl)) return;

  var url = cfg.supabaseUrl + "/rest/v1/app_release?select=latest_version,apk_url,notes,size_mb";
  var headers = { apikey: cfg.supabaseKey, Accept: "application/json" };
  if (cfg.supabaseKey.split(".").length === 3) headers.Authorization = "Bearer " + cfg.supabaseKey;

  fetch(url, { headers: headers })
    .then(function (r) { return r.ok ? r.json() : []; })
    .then(function (rows) {
      var r = rows && rows[0];
      if (!r || !/^\d+\.\d+\.\d+$/.test(r.latest_version || "")) return;
      if (/^https:\/\//.test(r.apk_url || "")) {
        document.querySelectorAll("[data-apk]").forEach(function (a) { a.href = r.apk_url; });
      }
      document.querySelectorAll("[data-version]").forEach(function (el) {
        el.textContent = "Version " + r.latest_version;
      });
      if (r.size_mb > 0) {
        document.querySelectorAll("[data-size]").forEach(function (el) {
          el.textContent = "about " + r.size_mb + " MB";
        });
      }
      if (r.notes) {
        document.querySelectorAll("[data-notes]").forEach(function (el) {
          el.textContent = "What's new: " + r.notes;   // textContent: never treated as HTML
          el.hidden = false;
        });
      }
    })
    .catch(function () { /* offline or not set up: keep the built-in values */ });
})();
