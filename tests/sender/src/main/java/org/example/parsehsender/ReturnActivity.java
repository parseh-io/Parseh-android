// SPDX-License-Identifier: GPL-3.0-or-later
package org.example.parsehsender;

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;

public final class ReturnActivity extends Activity {
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        TextView entry = new TextView(this);
        entry.setText(getIntent().getDataString());
        setContentView(entry);
    }
}
