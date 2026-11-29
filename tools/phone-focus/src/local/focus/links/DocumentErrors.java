package local.focus.links;

import java.net.URI;
import java.util.Objects;

/** Classify document failures separately from failed embedded resources. */
public final class DocumentErrors {
    private DocumentErrors() {}

    public static boolean isMainDocument(String failedUrl, String documentUrl) {
        if (failedUrl == null || documentUrl == null) return false;
        try {
            URI failed = new URI(failedUrl).normalize();
            URI document = new URI(documentUrl).normalize();
            if (!"https".equalsIgnoreCase(failed.getScheme()) || !"https".equalsIgnoreCase(document.getScheme())
                    || failed.getHost() == null || document.getHost() == null
                    || failed.getRawUserInfo() != null || document.getRawUserInfo() != null) return false;
            return failed.getHost().equalsIgnoreCase(document.getHost())
                && port(failed) == port(document)
                && path(failed).equals(path(document))
                && Objects.equals(failed.getRawQuery(), document.getRawQuery());
        } catch (Exception e) { return false; }
    }

    private static int port(URI url) { return url.getPort() == -1 ? 443 : url.getPort(); }
    private static String path(URI url) { return url.getRawPath().isEmpty() ? "/" : url.getRawPath(); }
}
