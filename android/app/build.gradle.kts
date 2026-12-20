plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// CI가 서명 키와 버전을 환경변수로 넘긴다(하모수집과 같은 방식, 키는 다르다).
// KEYSTORE_FILE이 없으면 release APK는 서명되지 않는다(로컬 빌드).
val keystoreFile: String? = System.getenv("KEYSTORE_FILE")

android {
    namespace = "com.hahamomo.hamohamo"
    compileSdk = 36  // androidx.browser 1.10(android-browser-helper 2.8.0)이 36을 요구한다. targetSdk는 35 그대로

    defaultConfig {
        // 바꾸면 업데이트가 아니라 새 앱이 된다. assetlinks.json(서버)의 package_name과 같아야 한다
        applicationId = "com.hahamomo.hamohamo"
        minSdk = 26
        targetSdk = 35
        versionCode = (System.getenv("VERSION_CODE") ?: "1").toInt()
        versionName = System.getenv("VERSION_NAME") ?: "dev"
    }

    signingConfigs {
        create("release") {
            if (keystoreFile != null) {
                storeFile = file(keystoreFile)
                storePassword = System.getenv("KEYSTORE_PASSWORD")
                keyAlias = System.getenv("KEY_ALIAS")
                keyPassword = System.getenv("KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (keystoreFile != null) signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    // Trusted Web Activity: chat.hahamomo.com을 Chrome 엔진으로 주소창 없이 띄운다. 알림 위임도 여기 있다
    implementation("com.google.androidbrowserhelper:androidbrowserhelper:2.8.0")
}
