package local.focus.links;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Bundle;
import android.view.View;
import android.webkit.*;
import android.widget.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;

public final class LinkActivity extends Activity {
    private static volatile Policy policy;
    private final ExecutorService checks = Executors.newSingleThreadExecutor();
    private WebView web;
    private TextView identity, status;
    private ValueCallback<Uri[]> upload;
    private String originPackage;
    private String documentUrl;
    private int generation;

    static synchronized Policy policy(android.content.Context context) {
        if (policy != null) return policy;
        try {
            policy = new Policy(lines(context, "adult.txt"));
            return policy;
        } catch (IOException e) { throw new IllegalStateException("Protection unavailable", e); }
    }

    private static Set<String> lines(android.content.Context c, String asset) throws IOException {
        Set<String> result = new HashSet<>();
        try (BufferedReader r = new BufferedReader(new InputStreamReader(c.getAssets().open(asset), "UTF-8"))) {
            for (String s; (s = r.readLine()) != null;) {
                s = s.trim();
                if (!s.isEmpty() && !s.startsWith("#") && !s.startsWith("//")) result.add(s);
            }
        }
        return result;
    }

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL); box.setBackgroundColor(Color.WHITE);
        box.setOnApplyWindowInsetsListener((v, insets) -> {
            v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(), insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        LinearLayout bar = new LinearLayout(this);
        Button close = new Button(this); close.setText("Close"); close.setOnClickListener(v -> close());
        identity = new TextView(this); identity.setTextSize(16); identity.setPadding(16, 24, 8, 16);
        bar.addView(close); bar.addView(identity, new LinearLayout.LayoutParams(0, -2, 1));
        box.addView(bar);
        status = new TextView(this); status.setPadding(28, 30, 28, 30); status.setTextSize(18);
        box.addView(status);
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false); s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSupportMultipleWindows(true); s.setJavaScriptCanOpenWindowsAutomatically(false);
        s.setSafeBrowsingEnabled(true); s.setMediaPlaybackRequiresUserGesture(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onCreateWindow(WebView v, boolean dialog, boolean gesture, android.os.Message msg) {
                if (!gesture) return false;
                WebView child = new WebView(LinkActivity.this);
                child.setWebViewClient(new WebViewClient() {
                    @Override public boolean shouldOverrideUrlLoading(WebView w, WebResourceRequest r) {
                        navigate(r.getUrl().toString()); w.destroy(); return true;
                    }
                    @Override public WebResourceResponse shouldInterceptRequest(WebView w, WebResourceRequest r) {
                        return new WebResourceResponse("text/plain", "UTF-8", new ByteArrayInputStream(new byte[0]));
                    }
                });
                ((WebView.WebViewTransport) msg.obj).setWebView(child); msg.sendToTarget(); return true;
            }
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (upload != null) upload.onReceiveValue(null);
                upload = callback;
                try { startActivityForResult(params.createIntent(), 41); }
                catch (android.content.ActivityNotFoundException e) { upload.onReceiveValue(null); upload = null; }
                return true;
            }
        });
        web.setDownloadListener((url, agent, disposition, mime, length) -> {
            if (!policy(this).allowed(url)) { message("This destination is blocked."); return; }
            checks.execute(() -> {
                if (!AdultCheck.permitted(Policy.host(url))) {
                    runOnUiThread(() -> message("This destination is blocked or protection is unavailable.")); return;
                }
                try {
                    DownloadManager.Request request = new DownloadManager.Request(Uri.parse(url));
                    String cookies = CookieManager.getInstance().getCookie(url);
                    if (cookies != null) request.addRequestHeader("Cookie", cookies);
                    request.addRequestHeader("User-Agent", agent);
                    request.setMimeType(mime);
                    request.setDestinationInExternalPublicDir(android.os.Environment.DIRECTORY_DOWNLOADS, URLUtil.guessFileName(url, disposition, mime));
                    request.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                    ((DownloadManager) getSystemService(DOWNLOAD_SERVICE)).enqueue(request);
                    runOnUiThread(() -> Toast.makeText(this, "Download started", Toast.LENGTH_SHORT).show());
                } catch (Exception ex) {
                    runOnUiThread(() -> Toast.makeText(this, "Download unavailable", Toast.LENGTH_SHORT).show());
                }
            });
        });
        web.setOnLongClickListener(v -> true); web.setLongClickable(false);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                if (!r.isForMainFrame()) return !policy(LinkActivity.this).allowed(r.getUrl().toString());
                navigate(r.getUrl().toString()); return true;
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                String url = r.getUrl().toString();
                if (url.startsWith("data:") || url.startsWith("blob:")) return null;
                String h = Policy.host(url);
                if (policy(LinkActivity.this).blockedHost(h) || !AdultCheck.permitted(h))
                    return new WebResourceResponse("text/plain", "UTF-8", 403, "Blocked", Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
                return null;
            }
            @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap icon) {
                if ("about:blank".equals(url)) return;
                if (!policy(LinkActivity.this).allowed(url)) { v.stopLoading(); message("This destination is blocked."); }
                else { documentUrl = url; identity.setText(Policy.host(url)); }
            }
            @Override public void onReceivedSslError(WebView v, SslErrorHandler h, SslError e) {
                boolean mainDocument = DocumentErrors.isMainDocument(e.getUrl(), documentUrl);
                h.cancel();
                if (mainDocument) message("Secure connection unavailable.");
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) message("Page unavailable. Close and return to your app.");
            }
        });
        box.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(box);
        accept(getIntent());
    }

    @Override protected void onNewIntent(Intent intent) { super.onNewIntent(intent); setIntent(intent); accept(intent); }
    private void accept(Intent intent) {
        generation++;
        documentUrl = null;
        web.stopLoading(); web.loadUrl("about:blank"); web.clearHistory();
        Uri referrer = getReferrer();
        originPackage = referrer != null && "android-app".equals(referrer.getScheme()) ? referrer.getHost() : null;
        if ("com.android.chrome".equals(originPackage) || getPackageName().equals(originPackage)) originPackage = null;
        String url = Intent.ACTION_VIEW.equals(intent.getAction()) ? intent.getDataString() : null;
        if (url == null) { message("Open a link from an app."); return; }
        navigate(url);
    }

    private void navigate(String url) {
        Uri original = Uri.parse(url);
        String scheme = original.getScheme();
        if (!"https".equals(scheme) && !"http".equals(scheme)) {
            if (Arrays.asList("tel", "sms", "mailto", "geo").contains(scheme)) {
                try { startActivity(new Intent(Intent.ACTION_VIEW, original)); } catch (Exception e) { message("No app available for this link."); }
            } else if (originPackage != null && scheme != null && !Arrays.asList("intent", "javascript", "file", "content", "data").contains(scheme)) {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, original).addCategory(Intent.CATEGORY_BROWSABLE).setPackage(originPackage)); close();
                } catch (Exception e) { message("Return to your app to continue."); }
            } else message("This link cannot be opened here.");
            return;
        }
        if (url.startsWith("http://")) url = "https://" + url.substring(7);
        // Search websites remain usable, but always request their restricted results mode.
        Uri parsed = Uri.parse(url);
        String searchHost = Policy.host(url);
        if (searchHost.matches("(?:www\\.)?google\\.(?:com|co\\.uk|ca|com\\.au|co\\.jp)") && parsed.getPath() != null && parsed.getPath().startsWith("/search"))
            url = safeSearch(parsed, "safe", "active");
        else if (searchHost.equals("www.bing.com") || searchHost.equals("bing.com")) url = safeSearch(parsed, "adlt", "strict");
        else if (searchHost.equals("duckduckgo.com") || searchHost.equals("www.duckduckgo.com")) url = safeSearch(parsed, "kp", "1");
        Policy p = policy(this);
        if (!p.allowed(url)) { message("This destination is blocked."); return; }
        String h = Policy.host(url);
        final String target = url;
        int version = ++generation;
        web.setVisibility(View.GONE); identity.setText(h); status.setText("Checking link…"); status.setVisibility(View.VISIBLE);
        checks.execute(() -> {
            boolean permitted = AdultCheck.permitted(h);
            runOnUiThread(() -> {
                if (isFinishing() || version != generation) return;
                if (!permitted) { message("This destination is blocked or protection is unavailable."); return; }
                documentUrl = target;
                status.setVisibility(View.GONE); web.setVisibility(View.VISIBLE); web.loadUrl(target);
            });
        });
    }

    private String safeSearch(Uri source, String key, String value) {
        Uri.Builder builder = source.buildUpon().clearQuery();
        for (String name : source.getQueryParameterNames())
            if (!name.equals(key)) for (String entry : source.getQueryParameters(name)) builder.appendQueryParameter(name, entry);
        return builder.appendQueryParameter(key, value).build().toString();
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == 41 && upload != null) {
            upload.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data)); upload = null;
        }
    }

    private void message(String text) {
        generation++;
        documentUrl = null;
        web.stopLoading(); web.loadUrl("about:blank");
        web.setVisibility(View.GONE); status.setText(text); status.setVisibility(View.VISIBLE);
    }
    private void close() { documentUrl = null; web.stopLoading(); web.loadUrl("about:blank"); web.clearHistory(); finishAndRemoveTask(); }
    @Override public void onBackPressed() { if (web.canGoBack()) web.goBack(); else close(); }
    @Override protected void onDestroy() {
        generation++; checks.shutdownNow();
        if (upload != null) upload.onReceiveValue(null);
        web.destroy(); super.onDestroy();
    }
}
