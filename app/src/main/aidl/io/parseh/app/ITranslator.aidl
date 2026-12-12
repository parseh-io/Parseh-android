package io.parseh.app;
interface ITranslator {
    /** One call of the app's translator (TranslatorService): {"value": …} or {"error", "code"} as JSON. */
    String call(String op, String model, String specJson, String textsJson);
    int pid();
}
