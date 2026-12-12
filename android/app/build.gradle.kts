import java.text.SimpleDateFormat
import java.util.Date
import java.util.TimeZone

plugins {
    id("com.android.application")
}

// Jede gebaute APK bekommt automatisch eine höhere Versionsnummer (Minuten seit 1.1.2026, UTC).
// So ersetzt Android beim Installieren einfach die ältere Version – Einstellungen bleiben erhalten.
// GitHub Actions übergibt die Nummer mit -PversionCode=…, damit Tag und App übereinstimmen.
val buildMinutes = (findProperty("versionCode") as String?)?.toInt()
    ?: ((System.currentTimeMillis() - 1767225600000L) / 60000L).toInt()
val buildStamp: String = SimpleDateFormat("yyyy.MM.dd-HHmm").apply { timeZone = TimeZone.getTimeZone("UTC") }
    .format(Date(1767225600000L + buildMinutes * 60000L))

// GitHub-Repository ("besitzer/name"), in dem die App nach Updates sucht. Leer = keine Update-Prüfung.
val updateRepo = (findProperty("updateRepo") as String?) ?: System.getenv("GITHUB_REPOSITORY") ?: ""

// Fester Release-Schlüssel (nur in GitHub Actions bzw. wenn die Umgebungsvariablen gesetzt sind)
val keystorePath: String? = System.getenv("KOMPASS_KEYSTORE")

android {
    namespace = "de.nachrichtenkompass.app"
    compileSdk = 37

    defaultConfig {
        applicationId = "de.nachrichtenkompass.app"
        minSdk = 26
        targetSdk = 37
        versionCode = buildMinutes
        versionName = "1.0 ($buildStamp)"
        buildConfigField("String", "UPDATE_REPO", "\"$updateRepo\"")
        manifestPlaceholders["appLabel"] = "@string/app_name"
    }

    buildFeatures {
        buildConfig = true
    }

    signingConfigs {
        if (keystorePath != null) {
            create("release") {
                storeFile = file(keystorePath)
                storePassword = System.getenv("KOMPASS_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("KOMPASS_KEY_ALIAS")
                keyPassword = System.getenv("KOMPASS_KEY_PASSWORD") ?: System.getenv("KOMPASS_KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = if (keystorePath != null) signingConfigs.getByName("release")
                            else signingConfigs.getByName("debug")
        }
        debug {
            // Test-Builds vom PC laufen als eigene App neben der offiziellen Version
            applicationIdSuffix = ".test"
            versionNameSuffix = " Test"
            manifestPlaceholders["appLabel"] = "Kompass Test"
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}
