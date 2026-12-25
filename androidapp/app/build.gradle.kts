plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.davidpovarsky.pureline"
    compileSdk { version = release(37) { minorApiLevel = 1 } }
    defaultConfig {
        applicationId = "com.davidpovarsky.pureline"
        minSdk = 29
        targetSdk = 36
        // Android replaces an installed app only by a higher number.
        versionCode = System.getenv("PURELINE_BUILD")?.toInt() ?: 1
        versionName = "0.2"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a", "x86_64") } // the last is the emulator
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        // The one place for the join address, as in the other apps.
        buildConfigField("String", "JOIN_URL", "\"https://pureline-130-110-238-163.nip.io\"")
    }
    buildFeatures { compose = true; buildConfig = true }
    compileOptions {
        isCoreLibraryDesugaringEnabled = true // WireGuard's library needs it
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    // The key lives outside Git. Without it the release build comes out unsigned.
    val key = System.getenv("PURELINE_KEYSTORE")
    if (key != null) signingConfigs.create("own") {
        storeFile = file(key)
        storePassword = System.getenv("PURELINE_KEYSTORE_PASSWORD")
        keyAlias = "pureline"
        keyPassword = System.getenv("PURELINE_KEYSTORE_PASSWORD")
    }
    buildTypes { release { isMinifyEnabled = false; signingConfig = signingConfigs.findByName("own") } }
    androidResources { noCompress += listOf("onnx", "bin") } // read in place, not copied to memory
    lint { error += "MissingTranslation"; error += "ExtraTranslation"; disable += listOf("GradleDependency", "NewerVersionAvailable", "OldTargetApi") }
    testOptions { unitTests.all { it.environment("PURELINE_ROOT", rootDir.parentFile.path) } }
}

dependencies {
    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.5")
    implementation("com.wireguard.android:tunnel:1.0.20260102")
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.32.0")
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.activity:activity-compose:1.13.1")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20250517") // the phone has its own copy
    androidTestImplementation(platform("androidx.compose:compose-bom:2026.12.00"))
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test:runner:1.7.0")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
