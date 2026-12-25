// SPDX-License-Identifier: GPL-3.0-or-later
// The site view's one capture (SiteActivity, SitePolicy). The app runs it in the site's page, and it answers a JSON
// string. Its shape is the one shape agreed with Parseh's link extension, so the Dictionary door has one reader:
//   {state: "wait"}   no list on the page yet (a browser check, a page still loading)
//   {state: "wait", list: true}   the list's container is there, not drawn yet (the view then follows no tap)
//   {state: "absent", content: null}   the site's "No results found."
//   {state: "entry", count, content: {summary: {shown, total} | null,
//       blocks: [{key, dictionary, headword, pron, source, pos, body}]}}
// `count` is the number of entries on the page (at most the first 100 are sent); SitePolicy keeps whole blocks under
// its limit and makes `truncated: {kept, of}` of it, and `count` itself goes no further.
// Each field is that element's text with its whitespace collapsed: no markup, no link, nothing outside the page's
// .words-container. The body is the long text, else the short one, unsplit: the site's || marks stay where they
// stand, and the door's reader splits the senses. The script changes nothing on the page and sends nothing.
(function () {
    var MAX_BLOCKS = 100;
    var FIELDS = {dictionary: '.glossary-text', headword: '.word', pron: '.pronunciation', source: '.source',
                  pos: '.grammatical-identity'};
    var BODY = ['.definitions .full-text', '.definitions .short-text'];
    // The text a person reads: without the site's scripts, styles and the like.
    function text(el) {
        if (!el) return '';
        var copy = el.cloneNode(true);
        Array.prototype.forEach.call(copy.querySelectorAll('script, style, noscript, template, iframe, object, embed'),
            function (n) { n.parentNode.removeChild(n); });
        return (copy.textContent || '').replace(/\s+/g, ' ').trim();
    }
    var DIGITS = /[\u06f0-\u06f9\u0660-\u0669]/g;
    function latin(s) {
        return s.replace(DIGITS, function (d) {
            var c = d.charCodeAt(0);
            return String(c >= 0x06f0 ? c - 0x06f0 : c - 0x0660);
        });
    }
    // "Showing 1-15 of 15 items." -> {shown: 15, total: 15}
    function summary(el) {
        if (!el) return null;
        var b = el.querySelectorAll('b');
        if (b.length < 2) return null;
        var range = latin(text(b[0])).match(/^(\d+)\s*-\s*(\d+)$/), total = latin(text(b[1])).match(/^\d+$/);
        if (!range || !total) return null;
        return {shown: Math.max(0, +range[2] - +range[1] + 1), total: +total[0]};
    }
    function block(el) {
        var holder = el.closest ? el.closest('[data-key]') : null;
        var b = {key: holder ? String(holder.getAttribute('data-key') || '') : ''};
        Object.keys(FIELDS).forEach(function (k) { b[k] = text(el.querySelector(FIELDS[k])); });
        var body = null;
        for (var i = 0; i < BODY.length && !body; i++) body = el.querySelector(BODY[i]);
        b.body = text(body);
        return b;
    }
    try {
        if (document.readyState !== 'complete') return JSON.stringify({state: 'wait'});
        var box = document.querySelector('.words-container');
        if (!box) return JSON.stringify({state: 'wait'});
        var entries = box.querySelectorAll('.word-wrapper');
        if (!entries.length) {
            // the list's container is there and not drawn yet: "list" tells the view that the check is behind it
            return JSON.stringify(box.querySelector('.list-view .empty') ? {state: 'absent', content: null}
                                                                         : {state: 'wait', list: true});
        }
        var blocks = [];
        for (var i = 0; i < entries.length && i < MAX_BLOCKS; i++) blocks.push(block(entries[i]));
        return JSON.stringify({state: 'entry', count: entries.length,
                               content: {summary: summary(box.querySelector('.summary')), blocks: blocks}});
    } catch (e) {
        return JSON.stringify({state: 'unreadable'});
    }
})()
