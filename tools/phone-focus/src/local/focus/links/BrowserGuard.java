package local.focus.links;

import android.accessibilityservice.AccessibilityService;
import android.content.Intent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.IntentFilter;
import android.content.pm.ResolveInfo;
import android.accessibilityservice.AccessibilityServiceInfo;
import android.net.Uri;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import java.util.Set;
import java.util.HashSet;

/** Prevent ordinary browser windows; LinkActivity is the sole general web entry. */
public final class BrowserGuard extends AccessibilityService {
    private long lastExit;
    private final Set<String> browsers = new HashSet<>();
    private final BroadcastReceiver installed = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) { configure(); }
    };

    @Override protected void onServiceConnected() {
        configure();
        IntentFilter filter = new IntentFilter(Intent.ACTION_PACKAGE_ADDED); filter.addDataScheme("package");
        if (android.os.Build.VERSION.SDK_INT >= 33) registerReceiver(installed, filter, Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(installed, filter);
    }

    private void configure() {
        browsers.clear(); browsers.add("com.android.chrome");
        Intent probe = new Intent(Intent.ACTION_VIEW, Uri.parse("https://example.org/")).addCategory(Intent.CATEGORY_BROWSABLE);
        for (ResolveInfo info : getPackageManager().queryIntentActivities(probe, android.content.pm.PackageManager.MATCH_ALL))
            if (!getPackageName().equals(info.activityInfo.packageName)) browsers.add(info.activityInfo.packageName);
        Set<String> watched = new HashSet<>(browsers);
        watched.add("com.android.settings"); watched.add("com.google.android.packageinstaller"); watched.add("com.android.packageinstaller");
        AccessibilityServiceInfo info = getServiceInfo(); info.packageNames = watched.toArray(new String[0]); setServiceInfo(info);
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent event) {
        String pkg = String.valueOf(event.getPackageName());
        if (!browsers.contains(pkg)) {
            AccessibilityNodeInfo settings = getRootInActiveWindow();
            if (settings != null && pkg.equals(String.valueOf(settings.getPackageName())) && ownProtectionControls(settings)) exit();
            return;
        }
        if (System.currentTimeMillis() - lastExit < 600) return;
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null || !pkg.contentEquals(root.getPackageName() == null ? "" : root.getPackageName())) return;
        exit();
    }

    private boolean ownProtectionControls(AccessibilityNodeInfo root) {
        boolean own = !root.findAccessibilityNodeInfosByText("Link Viewer").isEmpty();
        if (!own) return false;
        for (String label : new String[]{"Uninstall", "Force stop", "Deactivate", "Use Link Viewer protection", "Allow Link Viewer protection"})
            if (!root.findAccessibilityNodeInfosByText(label).isEmpty()) return true;
        return false;
    }

    private void exit() {
        lastExit = System.currentTimeMillis();
        performGlobalAction(GLOBAL_ACTION_HOME);
    }
    @Override public void onInterrupt() {}
    @Override public void onDestroy() {
        try { unregisterReceiver(installed); } catch (IllegalArgumentException ignored) {}
        super.onDestroy();
    }
}
