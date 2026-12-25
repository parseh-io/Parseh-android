// SPDX-License-Identifier: GPL-3.0-or-later
// Called by the shell at document start only on the embedded server's origin.
(function installAndroidBridge(deviceId, version, checkJobs, playerOffered, translatorOffered, siteOffered) {
    if (self !== top) return;
    const port = window.ParsehHost;
    const pending = new Map();
    let serial = 0;
    // The video door's YouTube player, in a WebView of the shell's own (PlayerHost.java). Its state comes back
    // on this port alone, and is handed to the one listener the door gave.
    let playerListener = null;
    port.onmessage = event => {
        const message = JSON.parse(event.data);
        if (message.player !== undefined) {
            if (playerListener) try { playerListener(message.player); } catch (e) { console.error(e); }
            return;
        }
        const {id, value, error, code} = message;
        const reply = pending.get(id);
        if (!reply) return;
        pending.delete(id);
        if (error) {
            const failure = new Error(error);
            if (code) failure.code = code;  // the translator's: "memory", "files" or "runtime"
            reply.reject(failure);
        } else reply.resolve(value);
    };
    function call(method, args = {}) {
        return new Promise((resolve, reject) => {
            const id = ++serial;
            pending.set(id, {resolve, reject});
            port.postMessage(JSON.stringify({id, method, args}));
        });
    }
    // WebView gives these File objects native content-provider backing. Videos and backups
    // can go straight from the picker's file into the page's existing fetch request.
    function pickFile(accept, multiple, capture) {
        return new Promise(resolve => {
            const input = document.createElement('input');
            input.type = 'file';
            input.multiple = !!multiple;
            input.accept = Array.isArray(accept) ? accept.join(',') : accept || '';
            if (capture) input.setAttribute('capture', capture);
            input.hidden = true;
            function finish() {
                const files = Array.from(input.files || []);
                input.remove();
                resolve(files);
            }
            input.onchange = input.oncancel = finish;
            document.body.appendChild(input);
            input.click();
        });
    }
    async function transfer(action, name, mime, bytes, text) {
        const blob = bytes instanceof Blob ? bytes : new Blob([bytes]);
        const token = await call('begin', {action, name, mime, text});
        if (!token) return action === 'save' ? {saved: false} : {shared: false};
        try {
            for (let offset = 0; offset < blob.size; offset += 48 * 1024) {
                const part = new Uint8Array(await blob.slice(offset, offset + 48 * 1024).arrayBuffer());
                const data = btoa(String.fromCharCode(...part));
                await call('write', {token, data});
            }
            return await call('finish', {token});
        } catch (error) {
            await call('abort', {token}).catch(() => {});
            throw error;
        }
    }
    // Only when the shell can load Parseh's player page: an older Parseh has none, and then the door embeds as before.
    const player = !playerOffered ? undefined : Object.freeze({
        open: (video, fs) => call('player', {op: 'open', video: String(video), fs: fs ? 1 : 0}),
        send: command => call('player', {op: 'send', command: JSON.parse(JSON.stringify(command || {}))}),
        place: (box, over) => call('player', {op: 'place', box: JSON.parse(JSON.stringify(box || {})),
            over: JSON.parse(JSON.stringify(over || [])), ratio: window.devicePixelRatio || 1}),
        close: () => call('player', {op: 'close'}),
        listen: fn => { playerListener = typeof fn === 'function' ? fn : null; }
    });
    // The app's translator (Parseh's docs/app.md, "The app's translator"): OPUS-MT's models, which the app runs with
    // ONNX Runtime in a process of its own. The model's files never cross the bridge: `model` is their folder,
    // relative to Parseh's home on the device, and `spec` the model's facts for one direction.
    const plain = value => JSON.parse(JSON.stringify(value === undefined ? null : value));
    const translator = !translatorOffered ? undefined : Object.freeze({
        about: () => call('translator', {op: 'about'}),
        load: (model, spec) => call('translator', {op: 'load', model: String(model), spec: plain(spec)}),
        translate: (model, spec, texts) => Array.isArray(texts)
            ? call('translator', {op: 'translate', model: String(model), spec: plain(spec),
                texts: texts.map(t => t == null ? '' : String(t))})
            : Promise.reject(Object.assign(new Error('texts is a list of strings'), {code: 'runtime'})),
        unload: () => call('translator', {op: 'unload'}).then(() => undefined)
    });
    // An online dictionary a program cannot read (Parseh's docs/dictionary.md, "Online dictionaries"; Dehkhoda): the
    // app shows the site's own page of the one word, the person passes its check if one appears, and the page's main
    // content comes back once: {state: "entry" | "absent", source, word, url, html, heading?}, or {state: "closed"} /
    // {state: "unreadable"}. The app makes the address from the word; nothing of the site is kept (SiteActivity).
    const onlineDictionary = !siteOffered ? undefined : Object.freeze({
        sources: () => ['dehkhoda'],
        lookUp: (source, word) => call('site', {source: String(source), word: String(word)})
    });
    window.ParsehApp = Object.freeze({
        player, translator, onlineDictionary,
        deviceId: () => deviceId, version: () => version, pickFile,
        save: (name, mime, bytes) => transfer('save', name, mime, bytes, ''),
        share: (name, mime, bytes, text) => transfer('share', name, mime, bytes, text || ''),
        // A text handed to Android's share sheet as a file, with a one-line message for the receiving app.
        shareFile: (name, mime, text, message) => transfer('share', name, mime || 'text/plain',
            new Blob([String(text)], {type: mime || 'text/plain'}), message || ''),
        // Resolves true only when the system clipboard holds the whole text; rejects with the reason otherwise.
        copyText: text => call('copyText', {text: String(text)}),
        // The clipboard's text, or null when it holds none.
        pasteText: () => call('pasteText'),
        saveUrl: (path, name) => call('saveUrl', {path, name}),
        notify: (title, text, link) => call('notify', {title, text, link}),
        scanCode: () => call('scanCode'), freeSpace: () => call('freeSpace'),
        network: () => call('network'), backgroundSync: () => call('backgroundSync'),
        setBackgroundSync: choice => call('setBackgroundSync', {choice}),
        // The page's own words for the ongoing notification.
        busy: record => call('busy', {record: JSON.parse(JSON.stringify(record || {}))}),
        idle: () => call('idle')
    });

    // Parseh announces each successful submission. Ask for notifications on the first one.
    window.addEventListener('parseh:job-sent', event => {
        if (!checkJobs || !event.detail || !event.detail.id) return;
        call('jobSent').then(asked => { if (asked) checkJobs = false; }).catch(() => {});
    });
    // The page says when notifications start to matter (the first pairing, the first sync) and why.
    // Android asks once, after the page's sentence. detail: {why: "<sentence>"}.
    const heard = new WeakSet();
    function wantsNotifications(event) {
        if (heard.has(event)) return;
        heard.add(event);
        const why = event.detail && typeof event.detail.why === 'string' ? event.detail.why : '';
        call('wantsNotifications', {why}).catch(() => {});
    }
    window.addEventListener('parseh:wants-notifications', wantsNotifications);
    document.addEventListener('parseh:wants-notifications', wantsNotifications);
    document.addEventListener('parseh:bridge', () => call('layout').catch(() => {}));
    let lastColor;
    function theme() {
        const meta = Array.from(document.querySelectorAll('meta[name="theme-color"]'))
            .find(m => !m.media || matchMedia(m.media).matches);
        const paint = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim();
        const canvas = document.createElement('canvas').getContext('2d');
        if (!canvas) return;
        canvas.fillStyle = '#ffffff';
        canvas.fillStyle = paint || (meta && meta.content) || getComputedStyle(document.body).backgroundColor;
        if (lastColor !== canvas.fillStyle) {
            lastColor = canvas.fillStyle;
            call('theme', {color: lastColor}).catch(() => {});
        }
    }
    document.addEventListener('DOMContentLoaded', () => {
        let queued = false;
        function updateTheme() {
            if (queued) return;
            queued = true;
            requestAnimationFrame(() => { queued = false; theme(); });
        }
        new MutationObserver(updateTheme).observe(document.documentElement, {
            attributes: true, attributeFilter: ['class', 'data-theme', 'data-scheme', 'style']
        });
        new MutationObserver(updateTheme).observe(document.head, {subtree: true, attributes: true, childList: true});
        matchMedia('(prefers-color-scheme: dark)').addEventListener('change', updateTheme);
        updateTheme();
    }, {once: true});
})
