package casa.karaoke.tv;

import android.app.Activity;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Bundle;
import android.view.WindowManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/** Só abre a tela /tv da ponte em tela cheia. Tudo o mais é a página. */
public class Main extends Activity {
    private WebView web;
    private String home;
    private boolean failed;
    private boolean recovering;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        // o link (com a chave da TV) chega na instalação e só vale na primeira vez,
        // para outro app do aparelho não conseguir trocar o endereço
        SharedPreferences saved = getPreferences(MODE_PRIVATE);
        home = saved.getString("url", null);
        String given = getIntent().getStringExtra("url");
        if (home == null && given != null && given.startsWith("http://")) {
            home = given;
            saved.edit().putString("url", home).apply();
        }

        web = new WebView(this);
        web.setBackgroundColor(0xff0b0c10);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setMediaPlaybackRequiresUserGesture(false); // emenda a próxima música sozinha
        settings.setUseWideViewPort(true);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                String host = request.getUrl().getHost();
                return home == null || host == null || !host.equals(Uri.parse(home).getHost());
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (!request.isForMainFrame() || failed) return;
                failed = recovering = true;
                message("Sem contato com o karaokê. Tentando de novo…");
                view.postDelayed(new Runnable() {
                    @Override
                    public void run() {
                        failed = false;
                        web.loadUrl(home);
                    }
                }, 5000);
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                // sem a entrada de erro no histórico, Voltar não cai nela. Só depois de um erro:
                // isto também dispara no pushState da música, e apagar ali faria Voltar sair do app
                if (recovering && !failed && url.startsWith("http")) {
                    recovering = false;
                    view.clearHistory();
                }
            }
        });
        setContentView(web);
        web.requestFocus();
        if (home == null) message("Instale pelo notebook: fire/instalar.sh");
        else web.loadUrl(home);
    }

    private void message(String text) {
        web.loadDataWithBaseURL(null, "<body style='background:#0b0c10;color:#fff;font:6vh sans-serif;padding:10vh'>" + text,
                "text/html", "utf-8", null);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onPause() {
        super.onPause();
        web.onPause(); // botão Início: a música não segue tocando por trás
        web.pauseTimers();
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
        web.resumeTimers();
    }
}
