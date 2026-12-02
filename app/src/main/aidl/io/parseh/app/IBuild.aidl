package io.parseh.app;
interface IBuild {
    /** One of Parseh's tools, run in this process: {"returncode", "stdout", "stderr"} as JSON. */
    String run(String script, String argvJson, String cwd);
    int pid();
}
