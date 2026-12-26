package com.davidpovarsky.pureline.sample;

import android.app.Activity;
import android.content.Intent;
import android.graphics.BitmapFactory;
import android.os.Bundle;
import android.util.Log;
import android.view.WindowManager;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import java.io.File;
import java.net.HttpURLConnection;
import java.net.URL;

/** Java, because in its own process a test package has no Kotlin library: the build leaves it to the tested app. */
public class Pictures extends Activity {
    @Override protected void onCreate(Bundle state) { super.onCreate(state); show(getIntent()); }
    @Override protected void onNewIntent(Intent intent) { super.onNewIntent(intent); show(intent); }

    private void show(Intent intent) {
        // "secure": a screen the app does not let anyone look at, as a bank does.
        if (intent.getBooleanExtra("secure", false)) getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
        LinearLayout column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        String names = intent.getStringExtra("pictures");
        for (String name : names == null ? new String[0] : names.split(",")) {
            ImageView view = new ImageView(this);
            view.setAdjustViewBounds(true);
            view.setPadding(0, 0, 0, 40);
            view.setImageBitmap(BitmapFactory.decodeFile(new File(getExternalFilesDir(null), name).getPath()));
            column.addView(view, new LinearLayout.LayoutParams(-1, -2));
        }
        ScrollView all = new ScrollView(this);
        all.setFitsSystemWindows(true);
        all.addView(column);
        setContentView(all);
        String page = intent.getStringExtra("page");
        if (page != null) new Thread(() -> Log.i("PurelineSample", intent.getStringExtra("name") + " " + answer(page))).start();
    }

    private static String answer(String page) {
        try {
            HttpURLConnection connection = (HttpURLConnection) new URL(page).openConnection();
            connection.setConnectTimeout(8_000);
            connection.setReadTimeout(8_000);
            return String.valueOf(connection.getResponseCode());
        } catch (Exception error) { return "none"; }
    }
}
