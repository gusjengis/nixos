package local.focus.links;

import java.net.IDN;
import java.net.URI;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;

/** Pure navigation policy, independent of Android and rendering. */
public final class Policy {
    private final Set<String> blocked;
    private static final Set<String> SOCIAL = new HashSet<>(Arrays.asList(
        "youtube.com", "youtu.be", "youtube-nocookie.com", "googlevideo.com", "ytimg.com",
        "facebook.com", "fb.com", "fb.watch", "fbcdn.net", "fbsbx.com", "messenger.com",
        "instagram.com", "cdninstagram.com", "threads.net", "threads.com",
        "tiktok.com", "tiktokv.com", "tiktokcdn.com", "musical.ly", "byteoversea.com",
        "twitter.com", "x.com", "t.co", "twimg.com", "periscope.tv",
        "reddit.com", "redd.it", "redditmedia.com", "redditstatic.com",
        "snapchat.com", "snap.com", "sc-cdn.net", "pinterest.com", "pin.it", "pinimg.com",
        "linkedin.com", "licdn.com", "tumblr.com", "twitch.tv", "ttvnw.net", "jtvnw.net",
        "bsky.app", "bsky.social", "bsky.network", "mastodon.social", "mastodon.online",
        "mstdn.social", "fosstodon.org", "lemmy.world", "lemmy.ml", "kbin.social",
        "9gag.com", "imgur.com", "ifunny.co", "quora.com", "weibo.com", "vk.com",
        "vkontakte.ru", "ok.ru", "dailymotion.com", "vimeo.com", "rumble.com",
        "odysee.com", "bitchute.com", "kick.com", "truthsocial.com", "gab.com",
        "onlyfans.com", "fansly.com", "patreon.com", "substack.com"));

    public Policy(Set<String> blocked) {
        this.blocked = new HashSet<>(blocked);
    }

    public static String normalize(String host) {
        if (host == null) return "";
        try {
            String h = IDN.toASCII(host, IDN.USE_STD3_ASCII_RULES).toLowerCase(Locale.ROOT);
            while (h.endsWith(".")) h = h.substring(0, h.length() - 1);
            return h;
        } catch (IllegalArgumentException e) { return ""; }
    }

    public static String host(String url) {
        try {
            URI u = new URI(url);
            if (!"https".equalsIgnoreCase(u.getScheme()) || u.getRawUserInfo() != null
                    || (u.getPort() != -1 && u.getPort() != 443)) return "";
            String h = normalize(u.getHost());
            if (!h.contains(".") || h.matches("[0-9.]+") || h.contains(":")) return "";
            return h;
        } catch (Exception e) { return ""; }
    }

    public static boolean under(String host, String parent) {
        return !parent.isEmpty() && (host.equals(parent) || host.endsWith("." + parent));
    }

    public boolean blockedHost(String h) {
        h = normalize(h);
        if (h.isEmpty()) return true;
        for (String part = h; part.contains("."); part = part.substring(part.indexOf('.') + 1)) {
            if (SOCIAL.contains(part) || blocked.contains(part)) return true;
        }
        return false;
    }

    public boolean allowed(String url) {
        return !blockedHost(host(url));
    }
}
