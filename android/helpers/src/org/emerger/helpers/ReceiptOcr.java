package org.emerger.helpers;

import android.content.Context;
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
 */
public class ReceiptOcr {

    /**
     * Implemented in Python. Never pass null: pyjnius crashes converting a null
     * String argument of a Python-implemented callback. Empty string = none.
     */
    public interface Callback {
        /**
         * text: everything read; layout: one line per text line, "height<TAB>text"
         * (the amount is the tallest number on a receipt); error: why it failed.
         */
        void onResult(String text, String layout, String error);
    }

    public static void read(Context ctx, String path, final Callback cb) {
        final TextRecognizer recognizer;
        final InputImage image;
        try {
            image = InputImage.fromFilePath(ctx, Uri.fromFile(new File(path)));
            recognizer = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS);
        } catch (Throwable e) {
            cb.onResult("", "", String.valueOf(e));
            return;
        }
        recognizer.process(image)
                .addOnSuccessListener(new OnSuccessListener<Text>() {
                    @Override
                    public void onSuccess(Text result) {
                        recognizer.close();
                        String text = result.getText();
                        StringBuilder layout = new StringBuilder();
                        for (Text.TextBlock block : result.getTextBlocks()) {
                            for (Text.Line line : block.getLines()) {
                                android.graphics.Rect box = line.getBoundingBox();
                                int height = box == null ? 0 : box.height();
                                layout.append(height).append('\t')
                                      .append(line.getText().replace('\n', ' ')).append('\n');
                            }
                        }
                        cb.onResult(text == null ? "" : text, layout.toString(), "");
                    }
                })
                .addOnFailureListener(new OnFailureListener() {
                    @Override
                    public void onFailure(Exception e) {
                        recognizer.close();
                        cb.onResult("", "", String.valueOf(e));
                    }
                });
    }
}
