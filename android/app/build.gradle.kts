import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
    id("com.google.devtools.ksp")
}

// Server the app talks to when it has internet. Override at build time:
//   ./gradlew assembleDebug -PserverUrl=https://crisisnet.onrender.com
// (10.0.2.2 is the host machine as seen from the Android emulator.)
val serverUrl = (project.findProperty("serverUrl") as String?) ?: "http://10.0.2.2:8000"
// Optional: bake the control room's public key (GET /api/v1/server-key) into the app, so a phone
// that has never been online can still verify ACKs:  -PserverKey=MFkwEwYH...
val serverKey = (project.findProperty("serverKey") as String?) ?: ""
// Optional: the control room's encryption key (encryption_key from /server-key), so even a phone
// that has never been online seals its location:  -PserverEncKey=MFkwEwYH...
val serverEncKey = (project.findProperty("serverEncKey") as String?) ?: ""
// Optional: the control room's SMS number for the SMS fallback, e.g. -PsmsNumber=+911234567890
val smsNumber = (project.findProperty("smsNumber") as String?) ?: ""

android {
    namespace = "com.crisisnet.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.crisisnet.app"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "1.0"
        buildConfigField("String", "DEFAULT_SERVER_URL", "\"$serverUrl\"")
        buildConfigField("String", "BUILT_IN_SERVER_KEY", "\"$serverKey\"")
        buildConfigField("String", "BUILT_IN_SERVER_ENC_KEY", "\"$serverEncKey\"")
        buildConfigField("String", "DEFAULT_SMS_NUMBER", "\"$smsNumber\"")
        // The map engine ships native code per CPU type. Real phones are ARM; add the emulator's
        // x86_64 copy only when asked (-Pemulator=true), to keep the shareable APK small.
        ndk {
            abiFilters += listOf("arm64-v8a", "armeabi-v7a")
            if (project.hasProperty("emulator")) abiFilters += "x86_64"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            // Debug-signed so the hackathon team can sideload it without a keystore.
            signingConfig = signingConfigs.getByName("debug")
        }
    }
    // Compress native code inside the APK: a much smaller file to pass phone to phone
    // ("Share the app" over Bluetooth / Quick Share), at the cost of a little install space.
    packaging { jniLibs { useLegacyPackaging = true } }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2025.06.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.compose.ui:ui-tooling-preview")
    debugImplementation("androidx.compose.ui:ui-tooling")

    implementation("androidx.core:core-ktx:1.16.0")
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.1")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.1")

    // Local storage
    implementation("androidx.room:room-runtime:2.7.2")
    implementation("androidx.room:room-ktx:2.7.2")
    ksp("androidx.room:room-compiler:2.7.2")

    // Background gateway sync
    implementation("androidx.work:work-runtime-ktx:2.10.2")

    // Mesh (Bluetooth / BLE / Wi-Fi via Nearby Connections) + GPS
    implementation("com.google.android.gms:play-services-nearby:19.3.0")
    implementation("com.google.android.gms:play-services-location:21.3.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-play-services:1.10.2")

    // Map with offline areas (vector tiles from OpenFreeMap: free, no API key)
    implementation("org.maplibre.gl:android-sdk:13.8.0")

    // Networking + JSON
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.9.0")

    testImplementation("junit:junit:4.13.2")
}
