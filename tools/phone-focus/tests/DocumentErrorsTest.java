import local.focus.links.DocumentErrors;

public final class DocumentErrorsTest {
    private static int assertions;
    private static void check(boolean expected, String failed, String document) {
        assertions++;
        if (DocumentErrors.isMainDocument(failed, document) != expected) throw new AssertionError("Document failure classification");
    }
    public static void main(String[] args) {
        String article = "https://www.manilatimes.net/2026/11/15/news/albanese-tries-jollibee-branches-to-open-in-australia-soon/2470237/amp";
        check(false, "https://pb.vuukle.com/", article);
        check(false, "https://www.manilatimes.net/widget", article);
        check(true, article, article);
        check(true, article, article + "#article");
        check(true, "https://EXAMPLE.COM:443/", "https://example.com");
        check(true, "https://example.com/a/../article", "https://example.com/article");
        check(false, "https://example.com/article?a=1", "https://example.com/article?a=2");
        check(false, "https://example.com:8443/", "https://example.com/");
        check(false, "https://example.com/", "https://other.example.com/");
        check(false, "https://example.com/old", "https://example.com/new");
        check(false, null, article);
        check(false, article, null);
        check(false, article, "about:blank");
        check(false, "https://user@example.com/", "https://example.com/");
        check(false, "http://example.com/", "https://example.com/");
        check(false, "not a URL", article);
        System.out.println(assertions + " document-error assertions passed");
    }
}
