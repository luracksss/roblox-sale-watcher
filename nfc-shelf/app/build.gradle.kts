plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.tagshelf.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.tagshelf.app"
        minSdk = 26
        targetSdk = 35
        // Each CI build gets a higher version code, so a new APK installs over the old one.
        val build = System.getenv("GITHUB_RUN_NUMBER")?.toIntOrNull() ?: 1
        versionCode = build
        versionName = "1.0.$build"
    }

    signingConfigs {
        // A fixed key so every build can update the last one. This key is in a public repo,
        // which is fine for sideloading your own app; set TAGSHELF_KEYSTORE* to use a private one.
        create("sideload") {
            storeFile = file(System.getenv("TAGSHELF_KEYSTORE") ?: "../signing/sideload.jks")
            storePassword = System.getenv("TAGSHELF_KEYSTORE_PASSWORD") ?: "tagshelf-sideload"
            keyAlias = System.getenv("TAGSHELF_KEY_ALIAS") ?: "tagshelf"
            keyPassword = System.getenv("TAGSHELF_KEY_PASSWORD") ?: "tagshelf-sideload"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("sideload")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.compose.ui:ui-tooling-preview")
    debugImplementation("androidx.compose.ui:ui-tooling")

    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("io.coil-kt:coil-compose:2.7.0")

    testImplementation("junit:junit:4.13.2")
}
