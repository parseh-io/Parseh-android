// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app.mt;

/**
 * A failure of the app's translator, with the {@code code} Parseh's page reads (docs/app.md, "When it fails"):
 * "memory" (not enough free memory to load the model: nothing is loaded), "files" (a file of the model missing or
 * unreadable: the Reading help offers to get it again) or "runtime" (anything else). The message is a sentence a
 * person can read.
 */
public final class TranslatorException extends Exception {
    public final String code;

    public TranslatorException(String code, String message) {
        super(message);
        this.code = code;
    }

    public TranslatorException(String code, String message, Throwable cause) {
        super(message, cause);
        this.code = code;
    }
}
