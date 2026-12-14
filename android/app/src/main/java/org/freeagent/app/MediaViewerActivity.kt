package org.freeagent.app

import android.graphics.BitmapFactory
import android.media.MediaPlayer
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.VideoView
import androidx.appcompat.app.AppCompatActivity
import java.io.File

/**
 * MEDIA VIEWER / PLAYER (v1.0.52): opens the local copy
 * Lille saved — image full-screen, video/audio with
 * play/pause, text read on the phone. Local files only;
 * nothing is uploaded to view. Derivatives (metadata)
 * delete with the copy (retention in AttachmentSense).
 */
class MediaViewerActivity : AppCompatActivity() {
    private var player: MediaPlayer? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val path = intent.getStringExtra("path") ?: ""
        val name = intent.getStringExtra("name") ?: "Attachment"
        val kind = AttachmentSense.viewerKind(
            intent.getStringExtra("kind") ?: "file")
        val file = File(path)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(0xFF000000.toInt())
            setPadding(32, 32, 32, 32)
        }
        root.addView(TextView(this).apply {
            text = name; textSize = 16f
            setTextColor(0xFFE8E2D9.toInt())
        })
        if (!file.exists()) {
            root.addView(TextView(this).apply {
                text = "The local copy is no longer on " +
                    "this phone (retention or deletion). " +
                    "Your original was never touched."
                setTextColor(0xFFE8E2D9.toInt())
            })
            setContentView(root); return
        }
        when (kind) {
            "image" -> root.addView(ImageView(this).apply {
                setImageBitmap(BitmapFactory.decodeFile(path))
                adjustViewBounds = true
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT)
            })
            "video" -> {
                val vv = VideoView(this)
                vv.setVideoURI(Uri.fromFile(file))
                root.addView(vv, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, 720))
                root.addView(Button(this).apply {
                    text = "Play / pause"
                    setOnClickListener {
                        if (vv.isPlaying) vv.pause()
                        else vv.start()
                    }
                })
            }
            "audio" -> root.addView(Button(this).apply {
                text = "Play / pause"
                setOnClickListener {
                    val p = player
                    if (p != null && p.isPlaying) p.pause()
                    else if (p != null) p.start()
                    else {
                        player = MediaPlayer().apply {
                            setDataSource(path); prepare(); start()
                        }
                    }
                }
            })
            "text" -> {
                val (text, truncated) = AttachmentSense
                    .extractText(file.readBytes())
                root.addView(ScrollView(this).apply {
                    addView(TextView(this@MediaViewerActivity)
                        .apply {
                            this.text = text +
                                if (truncated)
                                    "\n… (truncated)" else ""
                            setTextColor(0xFFE8E2D9.toInt())
                            gravity = Gravity.START
                        })
                })
            }
            else -> root.addView(TextView(this).apply {
                text = "Saved on this phone " +
                    "(${file.length() / 1024} KB). No " +
                    "viewer for this type yet."
                setTextColor(0xFFE8E2D9.toInt())
            })
        }
        setContentView(root)
    }

    override fun onDestroy() {
        try { player?.release() } catch (_: Exception) {}
        super.onDestroy()
    }
}
