package org.emerger.helpers;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.Paint;
import android.graphics.Rect;
import android.net.Uri;

import com.google.android.gms.tasks.OnFailureListener;
import com.google.android.gms.tasks.OnSuccessListener;
import com.google.mlkit.vision.common.InputImage;
import com.google.mlkit.vision.text.Text;
import com.google.mlkit.vision.text.TextRecognition;
import com.google.mlkit.vision.text.TextRecognizer;
import com.google.mlkit.vision.text.latin.TextRecognizerOptions;

import java.io.File;

/**
 * Reads the text in a receipt screenshot with Google ML Kit (on the phone, offline).
 *
 * Call read() from the app's main thread; ML Kit works in the background and
 * calls back on the main thread. (Doing this from a Python background thread
 * fails on Android: such threads can't see classes packaged in the app.)
 *
 * The screenshot is decoded here, put on a solid background (shared receipts can
 * be transparent PNGs: white text on "nothing" reads as a blank page), enlarged
 * when small, and, when the first read finds no digits, read again as a
 * high-contrast black-on-white copy (dark mode receipts).
 */
public class ReceiptOcr {

    /**
     * Implemented in Python. Never pass null: pyjnius crashes converting a null
     * String argument of a Python-implemented callback. Empty string = none.
     */
    public interface Callback {
        /**
         * text: everything read; layout: one line per text line, "height<TAB>text<TAB>l,t,r,b"
         * (the box as fractions of the picture)
         * (the amount is the tallest number on a receipt); error: why it failed.
         */
        void onResult(String text, String layout, String error);
    }

    private static final int MAX_SIDE = 4096;

    /** What we learnt about the picture; reported when nothing could be read. */
    static final class Info {
        int width, height;
        boolean dark;
        int transparentPct;
        int lightInk;    // mean brightness of the visible pixels, 0..255

        String describe() {
            return width + "x" + height + (dark ? ", dark" : ", light")
                    + (transparentPct > 0 ? ", " + transparentPct + "% transparent" : "");
        }
    }

    public static void read(Context ctx, String path, final Callback cb) {
        final TextRecognizer recognizer;
        final Bitmap src;
        try {
            recognizer = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS);
            src = decode(path);
        } catch (Throwable e) {
            cb.onResult("", "", String.valueOf(e));
            return;
        }
        if (src == null) {
            // Not something BitmapFactory knows: let ML Kit open the file itself.
            try {
                InputImage image = InputImage.fromFilePath(ctx, Uri.fromFile(new File(path)));
                process(recognizer, image, new Done() {
                    public void done(String text, String layout, String error) {
                        recognizer.close();
                        cb.onResult(text, layout, error);
                    }
                });
            } catch (Throwable e) {
                recognizer.close();
                cb.onResult("", "", "Couldn't open the image: " + e);
            }
            return;
        }
        final Info info = inspect(src);
        final Bitmap first;
        try {
            first = prepare(src, info, false);
        } catch (Throwable e) {
            recognizer.close();
            cb.onResult("", "", String.valueOf(e));
            return;
        }
        process(recognizer, InputImage.fromBitmap(first, 0), new Done() {
            public void done(final String text1, final String layout1, final String error1) {
                if (hasDigit(text1)) {
                    recognizer.close();
                    cb.onResult(text1, layout1, "");
                    return;
                }
                // Nothing useful: once more, as a high-contrast black-on-white copy.
                Bitmap second;
                try {
                    second = prepare(src, info, true);
                } catch (Throwable e) {
                    recognizer.close();
                    cb.onResult(text1, layout1, text1.isEmpty() ? String.valueOf(e) : "");
                    return;
                }
                process(recognizer, InputImage.fromBitmap(second, 0), new Done() {
                    public void done(String text2, String layout2, String error2) {
                        recognizer.close();
                        String text = join(text1, text2);
                        String layout = join(layout1, layout2);
                        String error = "";
                        if (text.trim().isEmpty()) {
                            String why = !error2.isEmpty() ? error2 : error1;
                            error = "No text found in the picture (" + info.describe() + ")"
                                    + (why.isEmpty() ? "" : ": " + why);
                        }
                        cb.onResult(text, layout, error);
                    }
                });
            }
        });
    }

    // ------------------------------------------------------------------ steps

    interface Done {
        void done(String text, String layout, String error);
    }

    private static void process(TextRecognizer recognizer, final InputImage image, final Done done) {
        final float iw = Math.max(1, image.getWidth()), ih = Math.max(1, image.getHeight());
        recognizer.process(image)
                .addOnSuccessListener(new OnSuccessListener<Text>() {
                    @Override
                    public void onSuccess(Text result) {
                        String text = result.getText();
                        StringBuilder layout = new StringBuilder();
                        for (Text.TextBlock block : result.getTextBlocks()) {
                            for (Text.Line line : block.getLines()) {
                                Rect box = line.getBoundingBox();
                                int height = box == null ? 0 : box.height();
                                layout.append(height).append('\t')
                                      .append(line.getText().replace('\n', ' ').replace('\t', ' '));
                                if (box != null) {
                                    // where the line is, as fractions of the picture (the app looks
                                    // at the big amount's first character there: ₹ or a digit?)
                                    layout.append('\t').append(String.format(java.util.Locale.US,
                                            "%.4f,%.4f,%.4f,%.4f", box.left / iw, box.top / ih,
                                            box.right / iw, box.bottom / ih));
                                }
                                layout.append('\n');
                            }
                        }
                        done.done(text == null ? "" : text, layout.toString(), "");
                    }
                })
                .addOnFailureListener(new OnFailureListener() {
                    @Override
                    public void onFailure(Exception e) {
                        done.done("", "", String.valueOf(e));
                    }
                });
    }

    static Bitmap decode(String path) {
        BitmapFactory.Options bounds = new BitmapFactory.Options();
        bounds.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(path, bounds);
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) {
            return null;
        }
        int sample = 1;
        while (Math.max(bounds.outWidth, bounds.outHeight) / sample > MAX_SIDE * 2) {
            sample *= 2;
        }
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inSampleSize = sample;
        o.inPreferredConfig = Bitmap.Config.ARGB_8888;
        return BitmapFactory.decodeFile(path, o);
    }

    /** Is it dark mode, and is the background see-through? (Samples a grid of pixels.) */
    static Info inspect(Bitmap b) {
        Info info = new Info();
        info.width = b.getWidth();
        info.height = b.getHeight();
        int steps = 80, seen = 0, clear = 0;
        long sum = 0;
        for (int i = 0; i < steps; i++) {
            for (int j = 0; j < steps; j++) {
                int x = (int) ((i + 0.5) * info.width / steps);
                int y = (int) ((j + 0.5) * info.height / steps);
                int c = b.getPixel(Math.min(x, info.width - 1), Math.min(y, info.height - 1));
                if (Color.alpha(c) < 128) {
                    clear++;
                    continue;
                }
                seen++;
                sum += (Color.red(c) * 299 + Color.green(c) * 587 + Color.blue(c) * 114) / 1000;
            }
        }
        info.transparentPct = clear * 100 / (steps * steps);
        info.lightInk = seen == 0 ? 255 : (int) (sum / seen);
        // Mostly transparent: what's visible is the text, so light text = dark receipt.
        info.dark = info.transparentPct > 50 ? info.lightInk > 128 : info.lightInk < 110;
        return info;
    }

    /**
     * A copy ML Kit reads well: opaque, at least ~1080 px wide, at most MAX_SIDE.
     * With contrast: grey, dark mode turned into dark text on white, contrast boosted.
     */
    static Bitmap prepare(Bitmap src, Info info, boolean contrast) {
        float scale = 1f;
        if (src.getWidth() < 1080) {
            scale = Math.min(2f, 1600f / src.getWidth());
        }
        int longest = Math.max(src.getWidth(), src.getHeight());
        if (longest * scale > MAX_SIDE) {
            scale = (float) MAX_SIDE / longest;
        }
        int w = Math.max(1, Math.round(src.getWidth() * scale));
        int h = Math.max(1, Math.round(src.getHeight() * scale));
        Bitmap out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(out);
        // See-through parts take the receipt's background colour.
        canvas.drawColor(info.dark ? Color.BLACK : Color.WHITE);
        Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG | Paint.ANTI_ALIAS_FLAG);
        if (contrast) {
            ColorMatrix m = new ColorMatrix();
            m.setSaturation(0f);
            if (info.dark) {
                m.postConcat(new ColorMatrix(new float[]{
                        -1, 0, 0, 0, 255,
                        0, -1, 0, 0, 255,
                        0, 0, -1, 0, 255,
                        0, 0, 0, 1, 0}));
            }
            float c = 1.6f, t = (-0.5f * c + 0.5f) * 255f;
            m.postConcat(new ColorMatrix(new float[]{
                    c, 0, 0, 0, t,
                    0, c, 0, 0, t,
                    0, 0, c, 0, t,
                    0, 0, 0, 1, 0}));
            paint.setColorFilter(new ColorMatrixColorFilter(m));
            if (info.dark) {
                // Inverting a black background gives white; draw it white up front.
                canvas.drawColor(Color.WHITE);
                Bitmap flat = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
                Canvas fc = new Canvas(flat);
                fc.drawColor(Color.BLACK);
                fc.drawBitmap(src, null, new Rect(0, 0, w, h),
                        new Paint(Paint.FILTER_BITMAP_FLAG | Paint.ANTI_ALIAS_FLAG));
                canvas.drawBitmap(flat, 0, 0, paint);
                flat.recycle();
                return out;
            }
        }
        canvas.drawBitmap(src, null, new Rect(0, 0, w, h), paint);
        return out;
    }

    static boolean hasDigit(String s) {
        for (int i = 0; i < s.length(); i++) {
            if (Character.isDigit(s.charAt(i))) {
                return true;
            }
        }
        return false;
    }

    static String join(String a, String b) {
        if (a.isEmpty()) return b;
        if (b.isEmpty()) return a;
        return a + "\n" + b;
    }
}
