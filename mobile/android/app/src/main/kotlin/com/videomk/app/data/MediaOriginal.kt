package com.videomk.app.data

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.MediaStore

/**
 * R352: Android hides the place of a photo or video from an app that is handed it by the system picker. Two things bring it back: the ACCESS_MEDIA_LOCATION permission (the person allows it once)
 * and asking the media provider for the ORIGINAL with [MediaStore.setRequireOriginal]. Without the permission (or on Android 9 and older, which hide nothing) the picked URI is used as it is, so
 * nothing ever fails because of this: the place is simply missing. The permission is only worth asking for while the person's "use photo locations" switch is on.
 */
object MediaOriginal {
    fun granted(context: Context): Boolean = Build.VERSION.SDK_INT < Build.VERSION_CODES.Q ||
        context.checkSelfPermission(Manifest.permission.ACCESS_MEDIA_LOCATION) == PackageManager.PERMISSION_GRANTED

    /** Whether the system would ask the person (Android 10+, not granted yet). */
    fun shouldAsk(context: Context, switchOn: Boolean): Boolean = switchOn && Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && !granted(context)

    /** The URI to read location from: the original when the app may have it, else [uri] unchanged. A URI the media provider does not own (a document from another app) stays as it is. */
    fun forReading(context: Context, uri: Uri): Uri {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q || !granted(context)) return uri
        if (com.videomk.app.core.PickedRead.isPickerUri(uri.authority, uri.pathSegments.firstOrNull())) return uri   // the system photo picker refuses "require original": the picked uri itself is read
        return try { MediaStore.setRequireOriginal(uri) } catch (e: Exception) { uri }
    }
}
