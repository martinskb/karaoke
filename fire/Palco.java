package casa.karaoke.tv;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.os.Handler;
import android.os.HandlerThread;
import android.text.TextPaint;
import android.text.TextUtils;
import android.util.Base64;
import android.util.Log;
import android.view.Choreographer;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.webkit.JavascriptInterface;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.concurrent.atomic.AtomicReferenceArray;

/**
 * A tela de cantar, desenhada pelo Android por cima da página. A página segue mandando em tudo
 * (som, fila, teclas, celular); aqui só se desenha, numa linha própria, a partir do relógio da música.
 */
public class Palco extends SurfaceView implements SurfaceHolder.Callback, Choreographer.FrameCallback {
    private static final float SMALL = 0.68f;     // tamanho da próxima frase
    private static final float LEAD = 0.03f;      // o quadro leva uns 2 ciclos até aparecer na TV
    private static final float JUMP = 0.32f, DROP = 0.6f;
    private static final float BEFORE = 2, SPAN = 6; // segundos da linha vocal: já passados e no total
    private static final String TAG = "palco";

    /** Uma linha escrita: o texto, onde está cada palavra e quando a cor passa por ela. */
    private static class Row {
        String text = "";
        float[] left, right, start, end;
        float[][] points;
    }

    private static class Line {
        Row[] rows;
        float size, start, end, width, height;
        int color;
    }

    private static class Song {
        Line[] lines;
        float offset;
        int fundo, faixa, baixo, ambar, claro;
        String title, singer;
        // todas as palavras em fila, para a casinha seguir de uma à outra
        float[] wordStart, wordEnd, wordLeft, wordRight, wordY;
        float[][] wordPoints;
        int[] wordLine;
        AtomicReferenceArray<Bitmap> masks;
        // linha vocal
        float hop;
        float[] notes;
        boolean[] sung;
        AtomicReferenceArray<Bitmap[]> tiles;

        float wordX(int w, float now) {
            float u = (now - wordStart[w]) / Math.max(.01f, wordEnd[w] - wordStart[w]);
            return mix(wordLeft[w], wordRight[w], filled(u, wordPoints[w]));
        }
    }

    private final Typeface big, bold;
    private final Handler ui = new Handler();
    private Handler pen, helper; // desenho; preparo das imagens
    private boolean alive;       // só na linha de desenho
    private int wide, high;

    private Song song;
    private Bitmap back, lit, dark, poster, sleeve;
    private float pos, rate = 1, duration; // segundos
    private long posAt;
    private boolean playing, halted, notesOn = true;
    private float haltShade;
    private String voice = "", after = "", count = "";
    private long countAt, busyUntil, keysUntil, sayUntil, sayAt;
    private String say = "";
    private int dots;
    private boolean sayError;
    private long openAt, closeAt;
    private int coverColor;
    private String call = "";

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint image = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Paint tint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final TextPaint text = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final Path house = new Path(), arrow = new Path();
    private final RectF box = new RectF();
    private final Matrix shift = new Matrix();
    private LinearGradient fadeQuiet, fadeSung, fadeDone;

    private int frames, late;
    private long lastFrame, worst, spent;

    private final Runnable failed;

    /** failed: a página volta a desenhar sozinha se uma música não abrir aqui */
    public Palco(Context context, Runnable failed) {
        super(context);
        this.failed = failed;
        big = Typeface.createFromAsset(context.getAssets(), "letra.ttf");
        bold = Typeface.createFromAsset(context.getAssets(), "texto.ttf");
        HandlerThread draw = new HandlerThread("palco", android.os.Process.THREAD_PRIORITY_DISPLAY);
        HandlerThread help = new HandlerThread("palco-letra", android.os.Process.THREAD_PRIORITY_BACKGROUND);
        draw.start();
        help.start();
        pen = new Handler(draw.getLooper());
        helper = new Handler(help.getLooper());
        setZOrderOnTop(true);
        setFocusable(false); // as teclas continuam indo para a página
        setVisibility(GONE);
        getHolder().addCallback(this);
        float[] points = {.5f, 0, 1, .42f, .86f, .42f, .86f, 1, .14f, 1, .14f, .42f, 0, .42f};
        for (int i = 0; i < points.length; i += 2) {
            if (i == 0) house.moveTo(points[i], points[i + 1]);
            else house.lineTo(points[i], points[i + 1]);
        }
        house.close();
        arrow.moveTo(0, 0);
        arrow.lineTo(1, .5f);
        arrow.lineTo(0, 1);
        arrow.close();
    }

    // ---------- o que a página manda ----------

    /** Os métodos chamados pela página (window.Palco). Só desenham: nenhum lê ou grava nada do aparelho. */
    public class Bridge {
        @JavascriptInterface
        public void open(final String json) {
            ui.post(() -> setVisibility(VISIBLE));
            helper.post(() -> {
                try {
                    Song made = read(new JSONObject(json));
                    pen.post(() -> show(made));
                } catch (JSONException | RuntimeException e) {
                    Log.e(TAG, "música não abriu", e);
                    ui.post(() -> {
                        setVisibility(GONE);
                        failed.run();
                    });
                }
            });
            JSONObject o = parse(json);
            pen.post(() -> { // a cor da cortina entra já, igual à da página
                song = null;
                back = poster = sleeve = null;
                coverColor = o.optInt("cover");
                call = o.optString("call");
                openAt = Long.MAX_VALUE;
                closeAt = 0;
                pos = 0;
                playing = halted = false;
                haltShade = 0;
                say = count = "";
                wake();
            });
        }

        @JavascriptInterface
        public void melody(final String json) {
            helper.post(() -> {
                JSONObject o = parse(json);
                JSONArray notes = o.optJSONArray("notes"), sung = o.optJSONArray("sung");
                if (notes == null || sung == null || notes.length() < 2) return;
                float[] heights = new float[notes.length()];
                boolean[] on = new boolean[heights.length];
                for (int i = 0; i < heights.length; i++) {
                    heights[i] = (float) notes.optDouble(i); // 0 embaixo, 1 no alto
                    on[i] = sung.optInt(i) == 1;
                }
                pen.post(() -> {
                    if (song == null) return;
                    song.hop = (float) o.optDouble("hop", 0.02);
                    song.sung = on;
                    song.tiles = new AtomicReferenceArray<>((int) (heights.length * song.hop / SPAN) + 1);
                    song.notes = heights;
                    wake();
                });
            });
        }

        /** kind: poster, sleeve, dark ou lit; data: imagem em base64 */
        @JavascriptInterface
        public void picture(final String kind, final String data) {
            helper.post(() -> {
                byte[] bytes = Base64.decode(data.substring(data.indexOf(',') + 1), Base64.DEFAULT);
                Bitmap picture = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
                if (picture == null) return;
                pen.post(() -> {
                    if (kind.equals("poster")) poster = picture;
                    if (kind.equals("sleeve")) sleeve = picture;
                    if (kind.equals("dark")) dark = picture;
                    if (kind.equals("lit")) lit = picture;
                    if (song != null) bake();
                });
            });
        }

        @JavascriptInterface
        public void clock(final double seconds, final boolean plays, final double speed, final double length) {
            long at = System.nanoTime();
            pen.post(() -> {
                float guess = time(at), error = (float) seconds - guess;
                boolean steady = plays && playing && Math.abs(error) < 0.12f;
                pos = steady ? guess + error * 0.15f : (float) seconds; // pequenas diferenças se acertam sem solavanco
                posAt = at;
                rate = (float) speed;
                duration = (float) length;
                if (playing != plays || Math.abs(error) > 0.12f) wake();
                playing = plays;
            });
        }

        @JavascriptInterface
        public void state(final String json) {
            JSONObject o = parse(json);
            pen.post(() -> {
                halted = o.optBoolean("paused");
                voice = o.optString("voice");
                after = o.optString("after");
                notesOn = o.optBoolean("notes", true);
                String next = o.optString("count");
                if (!next.equals(count)) countAt = System.nanoTime();
                count = next;
                wake();
            });
        }

        @JavascriptInterface
        public void say(final String words, final int lights, final boolean error, final int ms) {
            pen.post(() -> {
                if (System.nanoTime() > sayUntil) sayAt = System.nanoTime();
                say = words;
                dots = lights;
                sayError = error;
                sayUntil = System.nanoTime() + ms * 1000000L;
                wake();
            });
        }

        @JavascriptInterface
        public void keys(final int ms) {
            pen.post(() -> {
                keysUntil = System.nanoTime() + ms * 1000000L;
                wake();
            });
        }

        @JavascriptInterface
        public void close(final int color) {
            pen.post(() -> {
                coverColor = color;
                closeAt = System.nanoTime();
                wake();
            });
        }
    }

    /** Página recarregada ou app saindo: some sem animação. */
    void hide() {
        setVisibility(GONE);
        pen.post(() -> song = null);
    }

    private static JSONObject parse(String json) {
        try {
            return new JSONObject(json);
        } catch (JSONException e) {
            Log.e(TAG, "mensagem da página", e);
            return new JSONObject();
        }
    }

    // ---------- preparo ----------

    private Song read(JSONObject o) throws JSONException {
        Song s = new Song();
        int width = o.getInt("width");
        float base = (float) o.getDouble("size");
        s.offset = (float) o.optDouble("offset", 0);
        s.title = o.optString("title");
        s.singer = o.optString("singer");
        s.fundo = o.getInt("fundo");
        s.faixa = o.getInt("faixa");
        s.baixo = o.getInt("baixo");
        s.ambar = o.getInt("ambar");
        s.claro = o.getInt("claro");
        JSONArray lines = o.getJSONArray("lines");
        s.lines = new Line[lines.length()];
        s.masks = new AtomicReferenceArray<>(s.lines.length);
        int words = 0;
        TextPaint paint = letter();
        for (int i = 0; i < s.lines.length; i++) {
            JSONObject from = lines.getJSONObject(i);
            JSONArray rows = from.getJSONArray("rows");
            Line line = s.lines[i] = new Line();
            line.rows = new Row[rows.length()];
            line.size = base * (float) from.getDouble("scale");
            line.color = from.getInt("color");
            line.start = (float) from.getDouble("start");
            line.end = (float) from.getDouble("end");
            line.height = line.rows.length * line.size * 1.54f;
            paint.setTextSize(line.size);
            for (int r = 0; r < line.rows.length; r++) {
                JSONArray parts = rows.getJSONArray(r);
                int n = parts.length();
                Row row = line.rows[r] = new Row();
                row.left = new float[n];
                row.right = new float[n];
                row.start = new float[n];
                row.end = new float[n];
                row.points = new float[n][];
                for (int k = 0; k < n; k++) {
                    JSONArray part = parts.getJSONArray(k);
                    String word = part.getString(0);
                    String space = word.substring(0, word.indexOf(word.trim())); // o espaço pode vir antes ou depois da palavra
                    if (k == 0) word = word.substring(space.length());
                    else row.text += space;
                    row.left[k] = paint.measureText(row.text);
                    row.text += word.trim();
                    row.right[k] = paint.measureText(row.text);
                    row.text += word.substring(word.indexOf(word.trim()) + word.trim().length());
                    row.start[k] = (float) part.getDouble(1);
                    row.end[k] = (float) part.getDouble(2);
                    JSONArray points = part.optJSONArray(3);
                    row.points[k] = new float[points == null ? 0 : points.length()];
                    for (int j = 0; j < row.points[k].length; j++) row.points[k][j] = (float) points.getDouble(j);
                }
                line.width = Math.max(line.width, paint.measureText(row.text));
                words += n;
            }
            line.width = Math.min(line.width, width);
        }
        s.wordStart = new float[words];
        s.wordEnd = new float[words];
        s.wordLeft = new float[words];
        s.wordRight = new float[words];
        s.wordPoints = new float[words][];
        s.wordY = new float[words];
        s.wordLine = new int[words];
        int w = 0;
        for (int i = 0; i < s.lines.length; i++) {
            Line line = s.lines[i];
            for (int r = 0; r < line.rows.length; r++) {
                Row row = line.rows[r];
                for (int k = 0; k < row.left.length; k++, w++) {
                    s.wordLine[w] = i;
                    s.wordStart[w] = w > 0 ? Math.max(row.start[k], s.wordStart[w - 1]) : row.start[k];
                    s.wordEnd[w] = Math.max(s.wordStart[w], row.end[k]);
                    s.wordLeft[w] = row.left[k];
                    s.wordRight[w] = row.right[k];
                    s.wordPoints[w] = row.points[k];
                    s.wordY[w] = r * line.size * 1.54f;
                }
            }
        }
        return s;
    }

    private TextPaint letter() {
        TextPaint paint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        paint.setTypeface(big);
        paint.setLetterSpacing(-0.035f);
        return paint;
    }

    /** A frase vira uma máscara: a mesma imagem serve para a letra branca e para a colorida, em qualquer tamanho. */
    private Bitmap mask(Line line) {
        int edge = Math.round(line.size * 0.1f);
        Bitmap mask = Bitmap.createBitmap((int) line.width + 2 * edge + 1, (int) line.height + 1, Bitmap.Config.ALPHA_8);
        Canvas canvas = new Canvas(mask);
        TextPaint paint = letter();
        paint.setTextSize(line.size);
        for (int r = 0; r < line.rows.length; r++) {
            canvas.drawText(line.rows[r].text, edge, line.size * (r * 1.54f + 1.27f), paint);
        }
        mask.prepareToDraw();
        return mask;
    }

    /** Um pedaço de 6 s da linha vocal: [0] o fio das pausas, [1] o canto. */
    private Bitmap[] tile(Song s, int index) {
        int height = Math.round(high * 0.08f);
        Bitmap[] pair = new Bitmap[2];
        Canvas[] canvas = new Canvas[2];
        for (int i = 0; i < 2; i++) {
            pair[i] = Bitmap.createBitmap(wide, height, Bitmap.Config.ALPHA_8);
            canvas[i] = new Canvas(pair[i]);
        }
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setStrokeJoin(Paint.Join.ROUND);
        float unit = high / 540f, step = s.hop / SPAN * wide;
        int first = Math.max(0, (int) (index * SPAN / s.hop) - 1);
        int last = Math.min(s.notes.length - 1, (int) ((index + 1) * SPAN / s.hop) + 1);
        for (int from = first; from < last; ) {
            Path path = new Path();
            int to = from;
            path.moveTo(from * step - index * wide, noteY(s.notes[from], height, unit));
            do {
                to++;
                path.lineTo(to * step - index * wide, noteY(s.notes[to], height, unit));
            } while (to < last && s.sung[to] == s.sung[from]);
            paint.setStrokeWidth((s.sung[from] ? 2.5f : 1.5f) * unit);
            canvas[s.sung[from] ? 1 : 0].drawPath(path, paint);
            from = to;
        }
        return pair;
    }

    private static float noteY(float note, float height, float unit) {
        return height - 5 * unit - note * (height - 10 * unit);
    }

    private void show(Song made) {
        song = made;
        openAt = System.nanoTime() + (call.isEmpty() ? 0 : 1300) * 1000000L;
        prepare(0);
        bake();
        wake();
    }

    // deixa prontas as próximas frases e solta as que já passaram
    private void prepare(int at) {
        Song s = song;
        helper.post(() -> {
            for (int i = 0; i < s.lines.length; i++) {
                if (i < at - 2 || i > at + 4) s.masks.set(i, null);
                else if (s.masks.get(i) == null) s.masks.set(i, mask(s.lines[i]));
            }
        });
    }

    private void prepareTiles(int at) {
        Song s = song;
        helper.post(() -> {
            for (int i = 0; i < s.tiles.length(); i++) {
                if (i < at - 1 || i > at + 2) s.tiles.set(i, null);
                else if (s.tiles.get(i) == null) s.tiles.set(i, tile(s, i));
            }
        });
    }

    /** Tudo que não se mexe vira uma imagem só: fundo, cartaz, rua, capa e título. */
    private void bake() {
        if (wide == 0) return;
        Song s = song;
        Bitmap big = poster, small = sleeve, street = dark;
        int w = wide, h = high;
        helper.post(() -> {
            Bitmap made = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
            Canvas canvas = new Canvas(made);
            canvas.drawColor(s.fundo);
            Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG | Paint.ANTI_ALIAS_FLAG);
            if (big != null) home(canvas, big, w - h, 0, h, h, paint);
            if (street != null) canvas.drawBitmap(street, null, new RectF(0, h * .83f, w, h), paint);
            float pad = w * .05f, vh = h / 100f;
            if (small != null) home(canvas, small, pad, 3 * vh, 13 * vh, 15 * vh, paint);
            TextPaint words = new TextPaint(Paint.ANTI_ALIAS_FLAG);
            words.setTypeface(bold);
            words.setColor(s.claro);
            words.setTextSize(3.4f * vh);
            float left = pad + 13 * vh + w * .02f;
            boolean two = !s.singer.isEmpty();
            canvas.drawText(TextUtils.ellipsize(s.title, words, w * .4f, TextUtils.TruncateAt.END).toString(), left, (two ? 9.9f : 11.6f) * vh, words);
            words.setTextSize(2.6f * vh);
            if (two) canvas.drawText(TextUtils.ellipsize(s.singer, words, w * .4f, TextUtils.TruncateAt.END).toString(), left, 13.7f * vh, words);
            made.prepareToDraw();
            pen.post(() -> {
                if (song != s) return;
                back = made;
                wake();
            });
        });
    }

    // imagem recortada na forma de casa
    private static void home(Canvas canvas, Bitmap picture, float x, float y, float w, float h, Paint paint) {
        Path path = new Path();
        path.moveTo(x + w / 2, y);
        path.lineTo(x + w, y + h * .27f);
        path.lineTo(x + w, y + h);
        path.lineTo(x, y + h);
        path.lineTo(x, y + h * .27f);
        path.close();
        BitmapShader shader = new BitmapShader(picture, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP); // contorno liso, sem serrilhado
        Matrix fit = new Matrix();
        fit.setRectToRect(new RectF(0, 0, picture.getWidth(), picture.getHeight()), new RectF(x, y, x + w, y + h), Matrix.ScaleToFit.FILL);
        shader.setLocalMatrix(fit);
        paint.setShader(shader);
        canvas.drawPath(path, paint);
        paint.setShader(null);
    }

    // ---------- superfície e quadros ----------

    @Override
    public void surfaceCreated(SurfaceHolder holder) {
        pen.post(() -> {
            alive = true;
            wake();
            Choreographer.getInstance().removeFrameCallback(this);
            Choreographer.getInstance().postFrameCallback(this);
        });
    }

    @Override
    public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        pen.post(() -> {
            if (wide == width && high == height) return;
            wide = width;
            high = height;
            fadeQuiet = fade(0x1f, 0xffffff);
            fadeSung = fade(0x80, 0xffffff);
            fadeDone = fade(0xff, 0xffd66b);
            if (song != null) bake();
        });
    }

    // as pontas da linha vocal somem aos poucos
    private LinearGradient fade(int alpha, int color) {
        int full = alpha << 24 | color;
        return new LinearGradient(0, 0, wide, 0, new int[]{color, full, full, color}, new float[]{0, .12f, .85f, 1}, Shader.TileMode.CLAMP);
    }

    @Override
    public void surfaceDestroyed(SurfaceHolder holder) {
        // a superfície não pode sumir no meio de um desenho: espera o quadro em andamento acabar
        final java.util.concurrent.CountDownLatch done = new java.util.concurrent.CountDownLatch(1);
        pen.postAtFrontOfQueue(() -> {
            alive = false;
            Choreographer.getInstance().removeFrameCallback(this);
            done.countDown();
        });
        try {
            done.await(500, java.util.concurrent.TimeUnit.MILLISECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    private void wake() {
        busyUntil = System.nanoTime() + 1500000000L;
    }

    private float time(long nanos) {
        return playing ? pos + (nanos - posAt) / 1e9f * rate : pos;
    }

    @Override
    public void doFrame(long frame) {
        if (!alive) return;
        Choreographer.getInstance().postFrameCallback(this);
        // parado não se desenha: a TV segura a última imagem sozinha
        if (wide == 0 || (!playing && frame > Math.max(busyUntil, Math.max(sayUntil, keysUntil) + 500000000L))) {
            lastFrame = 0;
            return;
        }
        long began = System.nanoTime();
        Canvas canvas = getHolder().getSurface().lockHardwareCanvas();
        try {
            draw(canvas, frame);
        } finally {
            getHolder().getSurface().unlockCanvasAndPost(canvas);
        }
        if (closeAt > 0 && frame > closeAt + 260000000L) {
            closeAt = 0;
            song = null;
            playing = false;
            ui.post(() -> setVisibility(GONE));
        }
        measure(frame, System.nanoTime() - began);
    }

    // adb shell setprop log.tag.palco DEBUG: conta quadros a cada 5 s
    private void measure(long frame, long took) {
        if (lastFrame > 0) {
            frames++;
            if (frame - lastFrame > 25000000L) late++;
            worst = Math.max(worst, frame - lastFrame);
            spent += took;
        }
        lastFrame = frame;
        if (frames < 300) return;
        if (Log.isLoggable(TAG, Log.DEBUG)) {
            Log.d(TAG, frames + " quadros, " + late + " atrasados, pior " + worst / 1000000 + " ms, desenho " + spent / frames / 1000 + " us");
        }
        frames = late = 0;
        worst = spent = 0;
    }

    // ---------- desenho ----------

    private static float clamp(float v) {
        return Math.max(0, Math.min(1, v));
    }

    // sai e chega macio, sem tranco
    private static float ease(float v) {
        float u = clamp(v);
        return u * u * u * (u * (u * 6 - 15) + 10);
    }

    private static float mix(float a, float b, float u) {
        return a + (b - a) * u;
    }

    private static float out(float v) {
        return 1 - (float) Math.pow(1 - clamp(v), 4);
    }

    private static int alpha(int color, float a) {
        return (color & 0xffffff) | Math.round((color >>> 24) * clamp(a)) << 24;
    }

    // onde a rolagem está: frase do topo + fração a caminho da seguinte
    private float focus, shown, opened;
    private int counting;
    private int prepared = -1, preparedTile = -1;
    private Song preparedFor;

    private void draw(Canvas canvas, long frame) {
        Song s = song;
        if (s == null || back == null) {
            canvas.drawColor(coverColor | 0xff000000);
            return;
        }
        float raw = time(frame) + LEAD, now = raw - s.offset;
        haltShade += ((halted ? 1 : 0) - haltShade) * 0.2f;
        canvas.drawBitmap(back, 0, 0, null);
        street(canvas, s, raw);
        if (s.lines.length > 0) {
            scroll(s, now);
            canvas.save();
            canvas.clipRect(0, high * .21f, wide, high * .8f);
            lyrics(canvas, s, now);
            canvas.restore();
            ride(canvas, s, now, wide * .05f, shown * mix(1, .45f, haltShade)); // fora do recorte: o pulo passa do alto
        }
        counter(canvas, s, frame, now);
        lane(canvas, s, raw);
        header(canvas, s);
        controls(canvas, s, frame);
        notice(canvas, s, frame);
        cover(canvas, frame);
    }

    /** A posição sai só do relógio da música: voltar 5 s, pausar ou mudar a velocidade funciona sozinho. */
    private void scroll(Song s, float now) {
        int at = -1;
        for (int i = 0; i < s.lines.length && s.lines[i].start <= now; i++) at = i;
        shown = opened = 1;
        counting = 0;
        focus = Math.max(0, at);
        if (at + 1 < s.lines.length) {
            float next = s.lines[at + 1].start, left = next - now;
            float ended = at < 0 ? -1e6f : s.lines[at].end;
            if (next - ended >= 4 && now > ended + .6f) { // introdução ou solo: a letra sai e volta com a contagem
                if (now < ended + .9f) shown = 1 - (now - ended - .6f) / .3f;
                else {
                    focus = at + 1;
                    shown = clamp((3 - left) / .3f);
                    opened = ease(1 - left / .4f);
                }
                if (left <= 3 && next + s.offset >= 3) counting = (int) Math.ceil(left);
            } else if (at < 0) {
                opened = ease(1 - left / .4f);
            } else {
                // a troca acaba quando a frase nova começa a ser cantada
                float time = Math.max(.24f, Math.min(.5f, next - ended));
                time = Math.max(.01f, Math.min(time, next - s.lines[at].start));
                focus = at + ease(1 - left / time);
            }
        }
        int line = (int) focus;
        if (line != prepared || preparedFor != s) {
            prepared = line;
            if (preparedFor != s) preparedTile = -1;
            preparedFor = s;
            prepare(line);
        }
    }

    private float scaleOf(int i) {
        float away = i - focus;
        if (away <= 0) return away > -1 ? mix(SMALL, 1, opened) : 1;
        return mix(1, SMALL, Math.min(1, away));
    }

    private float topOf(Song s, int i) {
        int k = (int) focus;
        float y = high * .21f + anchor() - (focus - k) * s.lines[k].height;
        for (int j = k; j < i; j++) y += s.lines[j].height * scaleOf(j);
        return i < k ? y - s.lines[i].height : y;
    }

    private float anchor() {
        return Math.min(wide * .069f, high * .122f) * .3f; // a folga onde a casinha pula
    }

    private void lyrics(Canvas canvas, Song s, float now) {
        float bright = shown * mix(1, .45f, haltShade), pad = wide * .05f;
        if (bright <= 0) return;
        int k = (int) focus;
        float u = focus - k, top = high * .21f + anchor();
        // a faixa abraça a frase que chega e muda de altura com ela, em vez de fechar e abrir
        float tall = s.lines[k].height * (1 - u);
        if (u > 0) tall += s.lines[k + 1].height * scaleOf(k + 1) * Math.min(1, u * 2.5f);
        fill.setColor(alpha(s.faixa, bright));
        canvas.drawRect(0, top, wide * opened, top + tall * mix(SMALL, 1, opened), fill);
        for (int i = k; i < Math.min(s.lines.length, k + 3); i++) {
            float away = i - focus;
            float light = away <= 0 ? 1 + away * 1.5f : away < 1 ? mix(1, .7f, away) : .7f * (2 - away);
            light *= bright * mix(.7f, 1, opened < 1 && i == k ? opened : 1);
            if (light <= 0.01f) continue;
            line(canvas, s, i, pad, topOf(s, i), scaleOf(i), light, now);
        }
    }

    private void line(Canvas canvas, Song s, int i, float x, float y, float scale, float light, float now) {
        Line line = s.lines[i];
        Bitmap mask = s.masks.get(i);
        if (mask == null) s.masks.set(i, mask = mask(line)); // pulou para longe: faz agora
        float edge = Math.round(line.size * .1f), rowHigh = line.size * 1.54f;
        canvas.save();
        canvas.translate(x, y);
        canvas.scale(scale, scale);
        for (int r = 0; r < line.rows.length; r++) {
            Row row = line.rows[r];
            float sung = sweep(row, now), top = r * rowHigh, bottom = top + rowHigh;
            // linha que não cabe acima da onda some inteira, em vez de aparecer cortada
            float over = (y + bottom * scale - high * .8f) / (rowHigh * scale), seen = light * clamp(1 - over * 20);
            if (seen <= 0) continue;
            // os dois lados da borda se encontram no mesmo pixel: sem sombra branca em volta da cor
            if (sung < line.width) part(canvas, mask, edge, sung <= 0 ? -edge : sung, line.width + edge, top, bottom, alpha(s.claro, seen));
            if (sung > 0) part(canvas, mask, edge, -edge, Math.min(sung, line.width + edge), top, bottom, alpha(line.color, seen));
        }
        canvas.restore();
    }

    private void part(Canvas canvas, Bitmap mask, float edge, float from, float to, float top, float bottom, int color) {
        canvas.save();
        canvas.clipRect(from, top, to, bottom);
        tint.setColor(color);
        canvas.drawBitmap(mask, -edge, 0, tint);
        canvas.restore();
    }

    // até onde a cor já chegou nesta linha, em pixels
    private static float sweep(Row row, float now) {
        int n = row.start.length;
        float x = 0, at = row.start[0] - .18f;
        if (now <= at) return 0;
        for (int k = 0; k < n; k++) {
            float start = Math.max(at, row.start[k]), end = Math.max(start, row.end[k]);
            if (now < start) return mix(x, row.left[k], (now - at) / (start - at));
            if (now < end) return mix(row.left[k], row.right[k], filled((now - start) / (end - start), row.points[k]));
            x = row.right[k];
            at = end;
        }
        return 1e6f;
    }

    /** Uma casinha só: cai na entrada, desliza na ponta da cor (para na pausa) e pula apenas para trocar de linha. */
    private void ride(Canvas canvas, Song s, float now, float pad, float bright) {
        int k = -1, n = s.wordStart.length;
        for (int i = 0; i < n && s.wordStart[i] <= now; i++) k = i;
        boolean far = k + 1 < n && (k < 0 || s.wordStart[k + 1] - s.wordEnd[k] > 1.6f);
        float left = k + 1 < n ? s.wordStart[k + 1] - now : 1e6f, light = 1, lift = 0;
        if (far && left < DROP) {
            k++;
            lift = (left / DROP) * (left / DROP);
            light = clamp((DROP - left) / .15f);
        } else if (k < 0) return;
        else if (far || k + 1 >= n) light = 1 - clamp((now - s.wordEnd[k] - .3f) / .15f);
        light *= bright;
        if (light <= 0) return;
        int line = s.wordLine[k];
        float x = pad + s.wordX(k, now) * scaleOf(line), y = wordY(s, k), size = s.lines[line].size * scaleOf(line);
        int color = s.lines[line].color;
        if (!far && k + 1 < n) {
            int next = s.wordLine[k + 1];
            float begin = s.wordStart[k + 1];
            if (next == line && s.wordY[k + 1] == s.wordY[k]) {
                if (now > s.wordEnd[k]) x = mix(x, pad + s.wordLeft[k + 1] * scaleOf(next), (now - s.wordEnd[k]) / Math.max(.01f, begin - s.wordEnd[k]));
            } else {
                float u = 1 - left / Math.min(JUMP, Math.max(.01f, begin - s.wordStart[k]));
                if (u > 0) {
                    x = mix(x, pad + s.wordLeft[k + 1] * scaleOf(next), u);
                    y = mix(y, wordY(s, k + 1), u);
                    size = mix(size, s.lines[next].size * scaleOf(next), u);
                    if (u > .5f) color = s.lines[next].color;
                    lift = 4 * u * (1 - u);
                }
            }
        }
        float side = size * .36f;
        canvas.save();
        canvas.translate(x - side / 2, y + size * (.13f - .3f * lift));
        canvas.scale(side, side);
        fill.setColor(alpha(color, light));
        canvas.drawPath(house, fill);
        canvas.restore();
    }

    private float wordY(Song s, int w) {
        return topOf(s, s.wordLine[w]) + s.wordY[w] * scaleOf(s.wordLine[w]);
    }

    /** Quanto da palavra a cor já encheu (0 a 1). points: as frações ouvidas na voz, em instantes iguais; sem elas, anda por igual. */
    private static float filled(float u, float[] points) {
        u = clamp(u);
        float at = u * (points.length + 1);
        int i = Math.min((int) at, points.length);
        return mix(i > 0 ? points[i - 1] : 0, i < points.length ? points[i] : 1, at - i);
    }

    private void street(Canvas canvas, Song s, float raw) {
        if (lit == null || duration <= 0) return;
        float x = wide * clamp(raw / duration);
        canvas.save();
        canvas.clipRect(0, high * .83f, x, high);
        box.set(0, high * .83f, wide, high);
        canvas.drawBitmap(lit, null, box, image);
        canvas.restore();
    }

    private void lane(Canvas canvas, Song s, float raw) {
        if (!notesOn || s.tiles == null) return;
        float left = raw - BEFORE, top = high * .8f, here = wide * BEFORE / SPAN;
        int at = (int) Math.floor(left / SPAN);
        if (at != preparedTile) {
            preparedTile = at;
            prepareTiles(at);
        }
        for (int i = Math.max(0, at); i <= at + 1 && i < s.tiles.length(); i++) {
            Bitmap[] pair = s.tiles.get(i);
            if (pair == null) continue;
            float x = (i * SPAN - left) / SPAN * wide;
            strip(canvas, pair[0], x, top, fadeQuiet, 0, wide);
            strip(canvas, pair[1], x, top, fadeSung, here, wide);
            strip(canvas, pair[1], x, top, fadeDone, 0, here);
        }
        float f = Math.max(0, Math.min(s.notes.length - 1.001f, raw / s.hop));
        int k = (int) f;
        float unit = high / 540f, note = k + 1 < s.notes.length ? mix(s.notes[k], s.notes[k + 1], f - k) : s.notes[k];
        fill.setColor(s.ambar);
        canvas.drawCircle(here, top + noteY(note, high * .08f, unit), 4.5f * unit, fill);
    }

    private void strip(Canvas canvas, Bitmap mask, float x, float y, LinearGradient color, float from, float to) {
        canvas.save();
        canvas.clipRect(from, y, to, y + mask.getHeight());
        canvas.translate(x, y);
        shift.setTranslate(-x, 0); // o degradê fica parado na tela enquanto a linha anda
        color.setLocalMatrix(shift);
        tint.setColor(0xffffffff);
        tint.setShader(color);
        canvas.drawBitmap(mask, 0, 0, tint);
        tint.setShader(null);
        canvas.restore();
    }

    private void counter(Canvas canvas, Song s, long frame, float now) {
        String number = count;
        float beat = (frame - countAt) / 1e9f;
        if (number.isEmpty() && counting > 0) {
            number = String.valueOf(counting);
            float left = 0;
            for (Line line : s.lines) if (line.start > now) { left = line.start - now; break; }
            beat = counting - left;
        }
        if (number.isEmpty()) return;
        float u = out(beat / .32f);
        text.setTypeface(big);
        text.setTextSize(high * .19f);
        text.setColor(alpha(s.ambar, u));
        float x = wide * .95f - text.measureText(number), scale = mix(1.5f, 1, u);
        canvas.save();
        canvas.scale(scale, scale, x + high * .05f, high * .3f);
        canvas.drawText(number, x, high * .37f, text);
        canvas.restore();
    }

    private void header(Canvas canvas, Song s) {
        float vh = high / 100f, right = wide * .95f;
        text.setTypeface(bold);
        text.setTextSize(2.6f * vh);
        right = tag(canvas, voice, right, s.faixa, s.claro, 1);
        if (haltShade > .02f) right = tag(canvas, "Pausada", right, s.ambar, s.fundo, haltShade);
        if (after.isEmpty()) return;
        String name = TextUtils.ellipsize(after, text, wide * .2f, TextUtils.TruncateAt.END).toString();
        text.setColor(s.ambar);
        right -= text.measureText(name);
        canvas.drawText(name, right, 11.4f * vh, text);
        text.setColor(s.claro);
        canvas.drawText("A seguir ", right - text.measureText("A seguir "), 11.4f * vh, text);
    }

    private float tag(Canvas canvas, String words, float right, int ground, int ink, float light) {
        if (words.isEmpty()) return right;
        float side = wide * .014f, vh = high / 100f, left = right - text.measureText(words) - 2 * side;
        fill.setColor(alpha(ground, light));
        canvas.drawRect(left, 7.8f * vh, right, 13.2f * vh, fill);
        text.setColor(alpha(ink, light));
        canvas.drawText(words, left + side, 11.4f * vh, text);
        return left - wide * .02f;
    }

    private static final String[][] KEYS = {{"OK", " pausa"}, {"<>", " 5 s"}, {"^", " voz"}, {"v", " notas"}, {"≡", " tom"}, {"Voltar", " encerra"}};

    private void controls(Canvas canvas, Song s, long frame) {
        float light = clamp(1 + (keysUntil - frame) / 3e8f);
        if (light <= 0) return;
        float size = high * .023f, all = 0, y = high * .982f;
        text.setTypeface(bold);
        text.setTextSize(size);
        for (String[] key : KEYS) all += keyWidth(key[0], size) + text.measureText(key[1]);
        float gap = (wide * .9f - all) / (KEYS.length - 1), x = wide * .05f;
        for (String[] key : KEYS) {
            text.setColor(alpha(s.ambar, light));
            fill.setColor(alpha(s.ambar, light));
            if ("<>^v".contains(key[0])) {
                for (int i = 0; i < key[0].length(); i++) triangle(canvas, key[0].charAt(i), x + i * size * .75f, y - size * .68f, size * .62f);
            } else canvas.drawText(key[0], x, y, text);
            x += keyWidth(key[0], size);
            text.setColor(alpha(s.claro, light));
            canvas.drawText(key[1], x, y, text);
            x += text.measureText(key[1]) + gap;
        }
    }

    private float keyWidth(String key, float size) {
        return "<>^v".contains(key) ? key.length() * size * .75f : text.measureText(key);
    }

    private void triangle(Canvas canvas, char way, float x, float y, float size) {
        canvas.save();
        canvas.translate(x, y);
        canvas.rotate(way == '>' ? 0 : way == 'v' ? 90 : way == '<' ? 180 : 270, size / 2, size / 2);
        canvas.scale(size, size);
        canvas.drawPath(arrow, fill);
        canvas.restore();
    }

    private void notice(Canvas canvas, Song s, long frame) {
        if (say.isEmpty() || frame > sayUntil + 180000000L) return;
        float come = out((frame - sayAt) / 3.2e8f), go = clamp((frame - sayUntil) / 1.8e8f), light = Math.min(come, 1 - go);
        float vh = high / 100f, size = 3 * vh, lights = dots > 0 ? size * 2.4f : 0;
        text.setTypeface(bold);
        text.setTextSize(size);
        String words = TextUtils.ellipsize(say, text, wide * .8f, TextUtils.TruncateAt.END).toString();
        float w = text.measureText(words) + lights + 2.4f * size, x = wide * .95f - w + (1 - come + go) * 3 * size, y = 3 * vh;
        int ink = sayError ? 0xff4a0f0a : s.fundo;
        fill.setColor(alpha(sayError ? 0xffffb3a8 : s.ambar, light));
        canvas.drawRect(x, y, x + w, y + 2.8f * size, fill);
        for (int i = 0; i < 3 && dots > 0; i++) {
            fill.setColor(alpha(ink, i < dots ? light : light * .28f));
            canvas.drawRect(x + size * (1.2f + i * .72f), y + 1.15f * size, x + size * (1.7f + i * .72f), y + 1.65f * size, fill);
        }
        text.setColor(alpha(ink, light));
        canvas.drawText(words, x + 1.2f * size + lights, y + 1.75f * size, text);
    }

    // a mesma cortina da página: cobre de um lado e abre do outro
    private void cover(Canvas canvas, long frame) {
        fill.setColor(coverColor | 0xff000000);
        if (closeAt > 0) {
            float u = clamp((frame - closeAt) / 2.3e8f), grown = u * u * u;
            canvas.drawRect(0, high * .4f * (1 - grown), wide, mix(high * .4f, high, grown), fill);
            return;
        }
        float u = (frame - openAt) / 4.6e8f;
        if (u >= 1) return;
        canvas.drawRect(0, 0, wide * (1 - out(u)), high, fill);
        if (call.isEmpty() || u > 0) return;
        float v = 1 + (frame - openAt) / 1.3e9f, slide = v < .3f ? -.4f * (1 - out(v / .3f)) : v > .8f ? .3f * (v - .8f) / .2f : 0;
        text.setTypeface(big);
        text.setTextSize(Math.min(wide * .24f, high * .46f));
        float w = text.measureText(call), room = wide * .9f;
        if (w > room) text.setTextSize(text.getTextSize() * room / w);
        text.setColor(alpha(0xfff6eef2, v < .3f ? v / .3f : v > .8f ? (1 - v) / .2f : 1));
        canvas.drawText(call, wide * (.05f + slide), high * .5f + text.getTextSize() * .33f, text);
    }
}
