package local.focus.links;

import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.InputStream;
import java.net.URL;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import javax.net.ssl.HttpsURLConnection;

/** Independent encrypted classification, unaffected by the device's VPN resolver. */
public final class AdultCheck {
    private static final Map<String, Long> approved = new ConcurrentHashMap<>();
    public static boolean permitted(String host) {
        Long expiry = approved.get(host);
        if (expiry != null && expiry > System.currentTimeMillis()) return true;
        HttpsURLConnection c = null;
        try {
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            DataOutputStream q = new DataOutputStream(bytes);
            q.writeShort(0x4f31); q.writeShort(0x0100); q.writeShort(1);
            q.writeShort(0); q.writeShort(0); q.writeShort(0);
            for (String label : host.split("\\.")) {
                byte[] b = label.getBytes("US-ASCII");
                if (b.length == 0 || b.length > 63) return false;
                q.writeByte(b.length); q.write(b);
            }
            q.writeByte(0); q.writeShort(1); q.writeShort(1);
            c = (HttpsURLConnection) new URL("https://doh.cleanbrowsing.org/doh/adult-filter/").openConnection();
            c.setConnectTimeout(8000); c.setReadTimeout(8000);
            c.setInstanceFollowRedirects(false);
            c.setRequestMethod("POST"); c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/dns-message");
            c.setRequestProperty("Accept", "application/dns-message");
            c.getOutputStream().write(bytes.toByteArray());
            if (c.getResponseCode() != 200) return false;
            byte[] header = new byte[12];
            try (InputStream in = c.getInputStream()) {
                int off = 0;
                while (off < header.length) {
                    int n = in.read(header, off, header.length - off);
                    if (n < 0) return false;
                    off += n;
                }
            }
            boolean ok = header[0] == 0x4f && header[1] == 0x31
                && (header[2] & 0x80) != 0 && (header[3] & 15) == 0
                && ((header[6] & 255) * 256 + (header[7] & 255)) > 0;
            if (ok) approved.put(host, System.currentTimeMillis() + 300000);
            return ok;
        } catch (Exception e) { return false; }
        finally { if (c != null) c.disconnect(); }
    }
}
