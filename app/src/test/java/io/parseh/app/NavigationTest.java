// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

import org.junit.Test;

public class NavigationTest {
    @Test public void theHubAndTheShelvesLeaveTheApp() {
        assertNull(Navigation.parentOf("/"));
        assertNull(Navigation.parentOf("/index.html"));
        for (String shelf : Navigation.TOP) assertNull(shelf, Navigation.parentOf(shelf));
    }

    @Test public void aBookOrAVideoGoesToTheAppsShelf() {
        assertEquals("/m/books/", Navigation.parentOf("/books/persian/kelileh/reader/"));
        assertEquals("/m/videos/", Navigation.parentOf("/youtube/videos/abc/"));
    }

    @Test public void settingsSectionsGoToSettings() {
        assertEquals("/m/settings/", Navigation.parentOf("/m/settings/reading/"));
    }

    @Test public void aPageOfAShelfGoesToItsShelf() {
        assertEquals("/studio/", Navigation.parentOf("/studio/doc/lesson-1/"));
        assertEquals("/", Navigation.parentOf("/words/fa/"));
    }

    // Parseh a0.8.7's Dictionary door (Parseh's docs/dictionary.md, "On a device"): a shelf of the hub's.
    @Test public void theDictionaryDoorIsAShelf() {
        assertNull(Navigation.parentOf("/dictionary/"));
        assertEquals("/dictionary/", Navigation.parentOf("/dictionary/fa/"));
        assertEquals("/dictionary/", Navigation.parentOf("/dictionary/fa/e/fa.wiktionary:123"));
    }

    // Parseh a0.8.7's Texts shelf (Parseh's docs/app.md, "The Texts shelf in the app"): /texts/, no /m/, a shelf of the hub's.
    @Test public void theTextsShelfIsAShelf() {
        assertNull(Navigation.parentOf("/texts/"));
        assertEquals("/texts/", Navigation.parentOf("/texts/persian/0123456789ab/"));
        assertEquals("/texts/", Navigation.parentOf("/texts/arabic-egy/0123456789ab/"));
    }
}
