// SPDX-License-Identifier: GPL-3.0-or-later
// Called by the shell at document start only on the embedded server's origin.
(function installAndroidBridge(deviceId, version, checkJobs) {
    if (self !== top) return;
    const port = window.ParsehHost;
    const pending = new Map();
    let serial = 0;
    port.onmessage = event => {
        const {id, value, error} = JSON.parse(event.data);
        const reply = pending.get(id);
        if (!reply) return;
        pending.delete(id);
        if (error) reply.reject(new Error(error));
        else reply.resolve(value);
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
    window.ParsehApp = Object.freeze({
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
