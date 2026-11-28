plugins {
    id("com.android.application")
}
android {
    namespace = "org.example.parsehsender"
    compileSdk = 37
    defaultConfig {
        applicationId = "org.example.parsehsender"
        minSdk = 26
        targetSdk = 36
    }
}
androidComponents {
    beforeVariants(selector().withBuildType("release")) { it.enable = false }
}
