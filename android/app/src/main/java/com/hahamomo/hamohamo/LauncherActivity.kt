package com.hahamomo.hamohamo

import android.content.pm.PackageManager
import android.widget.Toast

/**
 * 하모하모 앱의 전부: chat.hahamomo.com을 Trusted Web Activity로 연다.
 *
 * Chrome으로 고정한다(매니페스트 LAUNCHING_BROWSER). 기본 브라우저가 삼성 인터넷이면 그쪽으로 떠서
 * 로그인 쿠키와 푸시 구독이 Chrome과 갈라지기 때문이다. Chrome이 없거나 꺼져 있으면 다른 브라우저로
 * 넘어가지 않고 안내만 띄운다.
 */
class LauncherActivity : com.google.androidbrowserhelper.trusted.LauncherActivity() {
    override fun launchTwa() {
        if (!chromeReady()) {
            Toast.makeText(this, R.string.chrome_missing, Toast.LENGTH_LONG).show()
            finish()
            return
        }
        super.launchTwa()
    }

    private fun chromeReady(): Boolean = try {
        packageManager.getApplicationInfo(CHROME, 0).enabled
    } catch (e: PackageManager.NameNotFoundException) {
        false
    }

    companion object {
        const val CHROME = "com.android.chrome"
    }
}
