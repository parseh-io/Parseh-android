// SPDX-License-Identifier: GPL-3.0-or-later
// The site view's one capture (SiteActivity, SitePolicy): run by the app in the site's page, it answers a JSON string.
// {state: "wait"} until the word's page holds the entries or the site's "No results found."; then
// {state: "entry" | "absent", html, heading}: the outerHTML of the page's main content (section > .words-container),
// without the site's scripts, styles, frames or forms. It changes nothing on the page and sends nothing anywhere.
(function () {
    try {
        if (document.readyState !== 'complete') return JSON.stringify({state: 'wait'});
        var box = document.querySelector('section .words-container') || document.querySelector('.words-container');
        if (!box) return JSON.stringify({state: 'wait'});
        var state = box.querySelector('[data-key] .word-wrapper') ? 'entry' : null;
        if (!state) {
            var empty = box.querySelector('.empty');
            if (empty && /No results found/i.test(empty.textContent || '')) state = 'absent';
        }
        if (!state) return JSON.stringify({state: 'wait'});
        var copy = box.cloneNode(true);
        Array.prototype.forEach.call(copy.querySelectorAll('script, style, iframe, object, embed, form, link, meta'),
            function (node) { node.parentNode.removeChild(node); });
        var section = box.closest ? box.closest('section') : null;
        var h1 = section ? section.querySelector('h1') : document.querySelector('h1');
        return JSON.stringify({state: state, html: copy.outerHTML,
            heading: h1 ? (h1.textContent || '').replace(/\s+/g, ' ').trim() : ''});
    } catch (e) {
        return JSON.stringify({state: 'unreadable'});
    }
})()
