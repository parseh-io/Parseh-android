plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

val payloadDir = layout.buildDirectory.dir("generated/parseh-assets")
val checkout = providers.gradleProperty("parsehCheckout")

android {
    namespace = "io.parseh.probe"
    compileSdk = 37
    defaultConfig {
        applicationId = "io.parseh.probe"
        minSdk = 24
        targetSdk = 36
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }
    sourceSets.getByName("main").assets.directories.add(payloadDir.get().asFile.path)
    androidResources { noCompress += "zip" }
}
androidComponents {
    beforeVariants(selector().withBuildType("release")) { it.enable = false }
}

chaquopy {
    sourceSets.getByName("main").apply {
        srcDir(rootProject.file("runtime"))
        exclude("**/__pycache__", "**/__pycache__/**", "**/*.pyc")
    }
    defaultConfig {
        version = "3.12"
        buildPython(providers.gradleProperty("buildPython").getOrElse("python3.12"))
        pip {
            install("-r", rootProject.file("gradle/python-base.txt").absolutePath)
            providers.gradleProperty("probeWheels").orNull?.let {
                options("--no-index", "--find-links", it, "--only-binary", ":all:")
                install("-r", rootProject.file("gradle/python-mobile.txt").absolutePath)
            }
        }
    }
}

providers.gradleProperty("probeWheels").orNull?.let { directory ->
    tasks.matching { it.name.startsWith("install") && it.name.endsWith("PythonRequirements") }.configureEach {
        inputs.files(fileTree(directory) { include("*.whl") }).withPathSensitivity(PathSensitivity.RELATIVE)
    }
}

val preparePayload = tasks.register<Exec>("preparePayload") {
    val output = payloadDir.get().file("parseh.zip").asFile
    commandLine("python3", rootProject.file("tools/payload.py"), "--variant", "debug", "--output", output)
    if (checkout.isPresent) args("--checkout", checkout.get())
}
val prepareModels = tasks.register<Exec>("prepareModels") {
    commandLine("python3", "-B", rootProject.file("tools/stage_models.py"), "--assets", payloadDir.get().asFile)
    providers.gradleProperty("probeWheels").orNull?.let { args("--wheelhouse", it) }
}
tasks.named("preBuild") { dependsOn(preparePayload, prepareModels) }
