// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import java.util.Arrays;
import java.util.List;

/** Where Android back goes from a page of Parseh's: plain Java, so the host's unit tests hold it. */
final class Navigation {
    private Navigation() {}

    // The shelves the hub opens. Back there leaves Parseh as it is, like the hub itself.
    static final List<String> TOP = Arrays.asList(
            "/", "/m/books/", "/m/videos/", "/m/docs/", "/m/decks/", "/studio/", "/exercises/", "/later/",
            // Parseh a0.8.7: the Dictionary door (Parseh's docs/dictionary.md, "On a device").
            "/dictionary/",
            // Parseh a0.8.7: the Texts shelf, at /texts/ in the app too (Parseh's docs/app.md, "The Texts shelf in the app").
            "/texts/");

    /** The page above PATH: its nearest shelf or section, or null on the hub and the top-level shelves. */
    static String parentOf(String path) {
        if (path == null || path.isEmpty() || path.equals("/index.html")) return null;
        if (!path.endsWith("/")) path = path.substring(0, path.lastIndexOf('/') + 1);
        else if (TOP.contains(path)) return null;
        else path = path.substring(0, path.lastIndexOf('/', path.length() - 2) + 1);
        while (path.length() > 1) {
            if (TOP.contains(path) || path.equals("/m/settings/")) return path;
            // A book's or a video's pages sit under the computer's shelf paths; the app's shelf stands above them.
            if (path.equals("/books/")) return "/m/books/";
            if (path.equals("/youtube/")) return "/m/videos/";
            path = path.substring(0, path.lastIndexOf('/', path.length() - 2) + 1);
        }
        return "/";
    }
}
