package com.davidpovarsky.pureline

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import java.io.File
import kotlinx.coroutines.launch

class AskReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext as App
        val answer = goAsync()
        app.scope.launch {
            when (intent.getStringExtra("do")) {
                "join" -> {
                    app.device.join(intent.getStringExtra("code").orEmpty(), "Android check")
                    app.device.saveCertificate { File(context.filesDir, "check.pem").writeText(it) }
                }
                "on" -> app.device.turnOn()
                "off" -> app.device.turnOff()
                "leave" -> app.device.leave()
            }
            app.device.refresh()
            val state = app.device.state.value
            answer.setResultData("${Sentence.of(state)} joined=${state.joined} level=${state.level} leftover=${state.leftover} problem=${state.problem}")
            answer.finish()
        }
    }
}
