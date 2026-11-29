import local.focus.links.Policy;
import java.util.*;

public final class PolicyTest {
    static int assertions;
    static void check(boolean expected, boolean actual, String label) {
        assertions++;
        if (expected != actual) throw new AssertionError(label);
    }
    public static void main(String[] args) {
        Policy p = new Policy(new HashSet<>(Arrays.asList("adult.example")));
        for (String host : Arrays.asList("youtube.com", "m.youtube.com", "youtu.be", "www.facebook.com", "reddit.com", "x.com", "instagram.com", "sub.adult.example"))
            check(false, p.allowed("https://" + host + "/"), host);
        for (String url : Arrays.asList("https://example.com/", "https://www.whatsapp.com/", "https://discord.com/", "https://accounts.google.com/"))
            check(true, p.allowed(url), url);
        for (String url : Arrays.asList("http://example.com/", "https://127.0.0.1/", "https://example.com@youtube.com/", "https://example.com:8443/", "file:///etc/hosts", "intent://x"))
            check(false, p.allowed(url), url);
        check(true, p.allowed("https://checkout.example.com/pay"), "payment");
        check(true, p.allowed("https://accounts.google.com/signin"), "sign-in");
        check(true, p.allowed("https://other.com/"), "unrelated site permitted");
        check(true, p.allowed("https://good.github.io/"), "hosted website permitted");
        check(true, p.allowed("https://google.com/search?q=x"), "search website is not browser UI");
        check(true, p.allowed("https://docs.google.com/document/"), "Google utility");
        check(false, p.allowed("https://YOUTUBE.COM./"), "normalization");
        System.out.println(assertions + " policy assertions passed");
    }
}
