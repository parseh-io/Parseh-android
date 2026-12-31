package io.parseh.app;
interface IBuild {
    /**
     * One of Parseh's tools, run in this process: {"returncode", "stdout", "stderr"} as JSON. `engine` is any
     * binder of the process that asks: when that process ends, however it ends, this one ends too.
     */
    String run(String script, String argvJson, String cwd, IBinder engine);
    int pid();
}
