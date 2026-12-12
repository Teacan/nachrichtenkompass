package de.nachrichtenkompass.app;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Color;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

/**
 * Zeigt die Online-Ausgabe des Nachrichtenkompass (Cloudflare Pages) in einer WebView.
 * Fremde Links (Originalartikel der Medien) öffnen im Browser des Handys.
 */
public class MainActivity extends Activity {

    static final String HOST = "nachrichtenkompass.pages.dev";
    static final String HOME = "https://" + HOST + "/";
    static final String OFFLINE = "file:///android_asset/offline.html";

    static final int LIGHT_BG = Color.parseColor("#f3ede3");
    static final int DARK_BG = Color.parseColor("#0d121a");

    private WebView web;
    private FrameLayout root;

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);

        root = new FrameLayout(this);
        web = new WebView(this);
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));
        setContentView(root);

        // Inhalte unter Statusleiste und Navigationsleiste freihalten (Android 15+ zeichnet randlos)
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            int t, b, l, r;
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                t = i.top; b = i.bottom; l = i.left; r = i.right;
            } else {
                t = insets.getSystemWindowInsetTop(); b = insets.getSystemWindowInsetBottom();
                l = insets.getSystemWindowInsetLeft(); r = insets.getSystemWindowInsetRight();
            }
            v.setPadding(l, t, r, b);
            return insets;
        });

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);          // Hell/Dunkel und Filter werden in localStorage gemerkt
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setSupportZoom(false);
        s.setMediaPlaybackRequiresUserGesture(true);
        s.setCacheMode(isOnline() ? WebSettings.LOAD_DEFAULT : WebSettings.LOAD_CACHE_ELSE_NETWORK);

        web.addJavascriptInterface(new Bridge(), "KompassApp");
        web.setWebViewClient(new Client());
        web.setBackgroundColor(LIGHT_BG);
        applyBars(false);

        if (state != null) web.restoreState(state);
        else web.loadUrl(HOME);

        // Sobald wieder Internet da ist: Offline-Hinweis automatisch durch die Seite ersetzen
        ConnectivityManager cm = getSystemService(ConnectivityManager.class);
        if (cm != null) {
            netCallback = new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(Network n) {
                    runOnUiThread(() -> {
                        if (OFFLINE.equals(web.getUrl())) {
                            web.getSettings().setCacheMode(WebSettings.LOAD_DEFAULT);
                            web.loadUrl(HOME);
                        }
                        checkForUpdate();   // falls die Prüfung beim Start mangels Netz nicht klappte
                    });
                }
            };
            cm.registerDefaultNetworkCallback(netCallback);
        }
        // Die Update-Prüfung läuft in onResume – also auch, wenn die App aus dem Hintergrund zurückkommt.
    }

    private ConnectivityManager.NetworkCallback netCallback;

    // ------------------------------------------------------------------ Update-Prüfung über GitHub-Releases
    static final long UPDATE_CHECK_EVERY = 3 * 60 * 60 * 1000L;   // nach erfolgreicher Prüfung höchstens alle 3 Stunden
    private volatile boolean updateCheckRunning = false;
    private boolean updateDialogShown = false;

    private void checkForUpdate() {
        String repo = BuildConfig.UPDATE_REPO;
        if (repo == null || repo.isEmpty()) return;               // lokale Test-Builds: keine Prüfung
        if (updateCheckRunning || updateDialogShown) return;
        SharedPreferences prefs = getSharedPreferences("update", MODE_PRIVATE);
        long now = System.currentTimeMillis();
        if (now - prefs.getLong("lastCheck", 0) < UPDATE_CHECK_EVERY) return;
        updateCheckRunning = true;

        new Thread(() -> {
            HttpURLConnection c = null;
            try {
                c = (HttpURLConnection) new URL("https://api.github.com/repos/" + repo + "/releases/latest").openConnection();
                c.setRequestProperty("Accept", "application/vnd.github+json");
                c.setRequestProperty("User-Agent", "Nachrichtenkompass-App");
                c.setConnectTimeout(8000);
                c.setReadTimeout(8000);
                int code = c.getResponseCode();
                if (code != 200) { Log.w("Kompass", "Update-Prüfung: HTTP " + code); return; }
                StringBuilder sb = new StringBuilder();
                try (BufferedReader r = new BufferedReader(new InputStreamReader(c.getInputStream(), StandardCharsets.UTF_8))) {
                    for (String line; (line = r.readLine()) != null; ) sb.append(line);
                }
                // erst jetzt als „geprüft“ merken – bei Fehlern wird beim nächsten Öffnen erneut nachgesehen
                prefs.edit().putLong("lastCheck", System.currentTimeMillis()).apply();
                JSONObject rel = new JSONObject(sb.toString());
                long latest = Long.parseLong(rel.optString("tag_name", "v0").replaceAll("[^0-9]", ""));
                if (latest <= BuildConfig.VERSION_CODE) return;
                if (latest == prefs.getLong("skipped", 0)) return;
                String apk = null;
                JSONArray assets = rel.optJSONArray("assets");
                for (int i = 0; assets != null && i < assets.length(); i++) {
                    JSONObject a = assets.getJSONObject(i);
                    if (a.optString("name").endsWith(".apk")) apk = a.optString("browser_download_url");
                }
                if (apk == null) return;
                final String url = apk;
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed() || updateDialogShown) return;
                    updateDialogShown = true;
                    new AlertDialog.Builder(this)
                        .setTitle("Neue Version verfügbar")
                        .setMessage("Für den Nachrichtenkompass gibt es ein Update. Nach dem Herunterladen die Datei öffnen – " +
                                    "die App wird aktualisiert, Ihre Einstellungen bleiben erhalten.")
                        .setPositiveButton("Herunterladen", (d, w) -> {
                            try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); }
                            catch (ActivityNotFoundException ignored) { }
                        })
                        .setNegativeButton("Später", null)
                        .setNeutralButton("Diese Version überspringen", (d, w) ->
                            prefs.edit().putLong("skipped", latest).apply())
                        .show();
                });
            } catch (Exception e) {
                Log.w("Kompass", "Update-Prüfung fehlgeschlagen: " + e);   // kein Netz o. Ä. – beim nächsten Öffnen erneut
            } finally {
                if (c != null) c.disconnect();
                updateCheckRunning = false;
            }
        }, "update-check").start();
    }

    @Override
    protected void onDestroy() {
        ConnectivityManager cm = getSystemService(ConnectivityManager.class);
        if (cm != null && netCallback != null) cm.unregisterNetworkCallback(netCallback);
        web.destroy();
        super.onDestroy();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        // Zuerst offene Fenster der Seite schließen (Beitrag, Filter-Menü), dann zurück, dann beenden
        web.evaluateJavascript(
            "(function(){var m=document.getElementById('modal');" +
            "if(m&&!m.classList.contains('hidden')){m.classList.add('hidden');return 1}" +
            "var f=document.getElementById('filters');" +
            "if(f&&f.classList.contains('open')){document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));return 1}" +
            "return 0})()",
            res -> {
                if ("1".equals(res)) return;
                if (web.canGoBack()) web.goBack();
                else finish();
            });
    }

    private boolean isOnline() {
        ConnectivityManager cm = getSystemService(ConnectivityManager.class);
        if (cm == null) return true;
        NetworkCapabilities c = cm.getNetworkCapabilities(cm.getActiveNetwork());
        return c != null && c.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET);
    }

    /** Status- und Navigationsleiste an Hell/Dunkel der Seite anpassen. */
    @SuppressWarnings("deprecation")
    void applyBars(boolean dark) {
        int bg = dark ? DARK_BG : LIGHT_BG;
        root.setBackgroundColor(bg);
        getWindow().getDecorView().setBackgroundColor(bg);
        if (Build.VERSION.SDK_INT < 35) {
            getWindow().setStatusBarColor(bg);
            getWindow().setNavigationBarColor(bg);
        }
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController c = getWindow().getInsetsController();
            if (c != null) {
                int mask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                c.setSystemBarsAppearance(dark ? 0 : mask, mask);
            }
        } else {
            View d = getWindow().getDecorView();
            int f = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
            d.setSystemUiVisibility(dark ? 0 : f);
        }
    }

    /** Von der Seite aufrufbar: meldet, ob der dunkle Modus aktiv ist. */
    class Bridge {
        @JavascriptInterface
        public void theme(String mode) {
            runOnUiThread(() -> applyBars("dark".equals(mode)));
        }
    }

    class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
            Uri u = req.getUrl();
            if (HOST.equals(u.getHost()) || "file".equals(u.getScheme())) return false;
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, u));
            } catch (ActivityNotFoundException ignored) { }
            return true;
        }

        /** App-eigene Anpassungen der Seite (z. B. keine seitlichen Ränder auf dem Handy). */
        private void injectAppCss(WebView view) {
            view.evaluateJavascript(
                "(function(){if(document.getElementById('kompass-app-css'))return;" +
                "var s=document.createElement('style');s.id='kompass-app-css';" +
                "s.textContent='.app{border-left:0 !important;border-right:0 !important}';" +
                "(document.head||document.documentElement).appendChild(s)})()", null);
        }

        @Override
        public void onPageCommitVisible(WebView view, String url) {
            injectAppCss(view);
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            injectAppCss(view);
            // Themenwechsel der Seite beobachten und an die App melden
            view.evaluateJavascript(
                "(function(){if(!window.KompassApp)return;var h=document.documentElement;" +
                "var send=function(){KompassApp.theme(h.dataset.theme==='dark'?'dark':'light')};send();" +
                "if(!window.__kompassObs){window.__kompassObs=new MutationObserver(send);" +
                "window.__kompassObs.observe(h,{attributes:true,attributeFilter:['data-theme']})}})()", null);
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
            if (!req.isForMainFrame()) return;
            // Erst den zwischengespeicherten Stand versuchen, sonst Offline-Hinweis
            WebSettings s = view.getSettings();
            if (s.getCacheMode() != WebSettings.LOAD_CACHE_ONLY && !req.getUrl().toString().startsWith("file:")) {
                s.setCacheMode(WebSettings.LOAD_CACHE_ONLY);
                view.loadUrl(HOME);
            } else {
                s.setCacheMode(WebSettings.LOAD_DEFAULT);
                view.loadUrl(OFFLINE);
            }
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (isOnline()) {
            web.getSettings().setCacheMode(WebSettings.LOAD_DEFAULT);
            // Nach längerer Pause neu laden, damit neue Nachrichten und Änderungen an der Seite sichtbar werden
            String url = web.getUrl();
            if (pausedAt > 0 && System.currentTimeMillis() - pausedAt > RELOAD_AFTER
                    && url != null && url.startsWith(HOME)) web.reload();
        }
        pausedAt = 0;
        checkForUpdate();
    }

    static final long RELOAD_AFTER = 10 * 60 * 1000L;
    private long pausedAt = 0;

    @Override
    protected void onPause() {
        super.onPause();
        pausedAt = System.currentTimeMillis();
    }
}
