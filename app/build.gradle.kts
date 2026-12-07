import groovy.json.JsonOutput
import groovy.json.JsonSlurper

plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

val lock = JsonSlurper().parse(rootProject.file("parseh.lock")) as Map<*, *>
val buildNumber = 6
val checkout = providers.gradleProperty("parsehCheckout")

val archive = providers.gradleProperty("parsehArchive")
val digest = providers.gradleProperty("parsehSha256")
val localArchive = archive.isPresent || digest.isPresent
val upstream = when {
    localArchive -> file(archive.get()).name.removePrefix("parseh-").removeSuffix(".zip")
    checkout.isPresent -> file(checkout.get()).resolve("VERSION").readText().trim()
    else -> lock["version"] as String
}

android {
    // Exercise the production configuration without accepting local inputs for release.
    if (localArchive) buildTypes.create("provisional") {
        initWith(buildTypes.getByName("release"))
        matchingFallbacks += "release"
    }
    namespace = "io.parseh.app"
    compileSdk = 37
    defaultConfig {
        applicationId = "io.parseh.app"
        minSdk = 26
        targetSdk = 36
        versionCode = buildNumber
        versionName = "$upstream ($buildNumber)"
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }
    buildFeatures { aidl = true; buildConfig = true }
    androidResources { noCompress += "zip" }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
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
            providers.gradleProperty("androidWheels").orNull?.let {
                options("--no-index", "--find-links", it, "--only-binary", ":all:")
                install("-r", rootProject.file("gradle/python-mobile.txt").absolutePath)
            }
        }
    }
}

// Chaquopy 17.2 visits asset directories in filesystem order. Sort the
// generated hash manifest while it is still the producing task's output.
tasks.matching { it.name.endsWith("PythonBuildAssets") }.configureEach {
    doLast {
        fun orderKeys(value: Any?): Any? = when (value) {
            is Map<*, *> -> value.entries.associate { (k, v) -> k as String to orderKeys(v) }.toSortedMap()
            is List<*> -> value.map(::orderKeys)
            else -> value
        }
        val manifest = outputs.files.singleFile.resolve("chaquopy/build.json")
        manifest.writeText(JsonOutput.toJson(orderKeys(JsonSlurper().parse(manifest))))
    }
}

providers.gradleProperty("androidWheels").orNull?.let { directory ->
    tasks.matching { it.name.startsWith("install") && it.name.endsWith("PythonRequirements") }.configureEach {
        inputs.files(fileTree(directory) { include("*.whl") }).withPathSensitivity(PathSensitivity.RELATIVE)
    }
}

(if (localArchive) listOf("debug", "release", "provisional") else listOf("debug", "release")).forEach { buildKind ->
    val generated = layout.buildDirectory.dir("generated/payload/$buildKind").get().asFile
    val assets = generated.resolve("assets")
    val res = generated.resolve("res")
    android.sourceSets.getByName(buildKind).apply {
        this.assets.directories.add(assets.path)
        this.res.directories.add(res.path)
    }
    val kind = buildKind.replaceFirstChar(Char::uppercaseChar)
    val prepare = tasks.register<Exec>("prepare${kind}Parseh") {
        commandLine("python3", rootProject.file("tools/payload.py"), "--variant", if (buildKind == "provisional") "debug" else buildKind,
            "--output", assets.resolve("parseh.zip"), "--resources", res)
        if (localArchive) args("--archive", archive.get(), "--sha256", digest.get())
        if (checkout.isPresent) args("--checkout", checkout.get())
        doLast {
            if (buildKind != "debug" && !providers.gradleProperty("androidWheels").isPresent) {
                throw GradleException("Release needs Android wheels for HEIC, PDF figures and Chinese analysis (-PandroidWheels). See docs/embedding.md.")
            }
        }
    }
    val models = tasks.register<Exec>("prepare${kind}Models") {
        commandLine("python3", "-B", rootProject.file("tools/stage_models.py"), "--assets", assets)
        providers.gradleProperty("androidWheels").orNull?.let { args("--wheelhouse", it) }
    }
    tasks.matching { it.name == "pre${kind}Build" }.configureEach { dependsOn(prepare, models) }
}

dependencies {
    implementation("androidx.activity:activity:1.13.0")
    implementation("androidx.core:core:1.19.1")
    implementation("androidx.webkit:webkit:1.15.0")
    implementation("androidx.work:work-runtime:2.12.0")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
}
