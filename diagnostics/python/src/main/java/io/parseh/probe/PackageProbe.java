// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.probe;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.os.Bundle;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.File;
import java.io.InputStream;
import java.io.FileOutputStream;
import org.json.JSONObject;

public final class PackageProbe extends Instrumentation {
    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }

    public void stage(String name) {
        Bundle status = new Bundle();
        status.putString("stage", name);
        sendStatus(1, status);
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        int code = Activity.RESULT_CANCELED;
        try {
            Context ctx = getTargetContext();
            stage("start Python");
            Python.start(new AndroidPlatform(ctx));
            stage("install language models");
            Python.getInstance().getModule("android_models").callAttr("setup",
                    ctx.getApplicationInfo().sourceDir, ctx.getNoBackupFilesDir().getPath());
            File archive = new File(ctx.getCacheDir(), "parseh.zip");
            stage("copy Parseh archive");
            try (InputStream input = ctx.getAssets().open("parseh.zip");
                 FileOutputStream output = new FileOutputStream(archive)) {
                byte[] buffer = new byte[65536];
                int count;
                while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            }
            stage("load package probe");
            String evidence = Python.getInstance().getModule("package_probe")
                    .callAttr("run", archive.getPath(), this).toString();
            result.putString("features", evidence);
            if (new JSONObject(evidence).getBoolean("all_passed")) code = Activity.RESULT_OK;
        } catch (Exception e) {
            result.putString("failure", android.util.Log.getStackTraceString(e));
        }
        finish(code, result);
    }
}
