package io.parseh.app;
import android.os.Bundle;
interface IEngine {
    boolean isReady();
    Bundle ready();
    oneway void setUiVisible(boolean visible);
    void syncNow(String backgroundChoice, long workerId);
    void finishBackgroundSession(long workerId, boolean allowContinuation);
    oneway void pageWork(String record);
}
