// Vexrack Branding - strips GLPI mentions, declutters nav, adds ServiceNow-style pinning.
(function () {
    'use strict';

    // ------------------------------------------------------------------
    // Workspace configuration - edit these lists to tune the interface.
    // hiddenMenus: exact top-level menu names to remove.
    // hiddenHrefs: href prefixes of menu items to remove.
    // defaultPins: pins seeded on first run (user can change afterwards).
    // ------------------------------------------------------------------
    var VX_CONFIG = {
        hiddenMenus: ['Management', 'Tools'],
        hiddenHrefs: [
            '/front/problem',
            '/front/change',
            '/front/ticketrecurrent',
            '/front/recurrentchange',
            '/front/planning.php',
            '/front/reservation',
            '/front/reminder',
            '/front/rssfeed',
            '/front/knowbaseitem'
        ],
        defaultPins: [
            { href: '/front/central.php', label: 'Dashboard', icon: 'ti-dashboard' },
            { href: '/front/ticket.php', label: 'Tickets', icon: 'ti-alert-circle' },
            { href: '/front/ticket.form.php', label: 'Create ticket', icon: 'ti-plus' }
        ]
    };

    var PIN_KEY = 'vx_pins_v1';

    // ---------- GLPI mention scrubbing ----------

    function stripTitle() {
        if (document.title.indexOf('GLPI') !== -1) {
            document.title = document.title.replace(/GLPI/g, 'Vexrack IT').replace(/\s+-\s+Vexrack IT\s+-\s+/, ' - ');
        }
    }

    function swapFavicon() {
        var links = document.querySelectorAll('link[rel*="icon"]');
        for (var i = 0; i < links.length; i++) {
            if (links[i].href.indexOf('/pics/logos/') === -1) {
                links[i].href = '/pics/logos/logo-G-100-black.png';
                links[i].type = 'image/png';
            }
        }
    }

    function relabelAuth() {
        var sel = document.querySelector('select[name="auth"]');
        if (sel) {
            for (var i = 0; i < sel.options.length; i++) {
                if (/GLPI/i.test(sel.options[i].text)) {
                    sel.options[i].text = sel.options[i].text.replace(/GLPI/i, 'Vexrack IT');
                }
            }
        }
    }

    function scrubText() {
        var scope = document.querySelector('.page-anonymous') || document.body;
        var walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT, null);
        var node;
        var nodes = [];
        while ((node = walker.nextNode())) {
            if (node.nodeValue && node.nodeValue.indexOf('GLPI') !== -1 && node.nodeValue.length < 200) {
                nodes.push(node);
            }
        }
        nodes.forEach(function (n) {
            n.nodeValue = n.nodeValue.replace(/GLPI/g, 'Vexrack IT');
        });
    }

    function scrubAttrs() {
        var attrs = ['alt', 'aria-label', 'title', 'placeholder'];
        var all = document.querySelectorAll('[alt], [aria-label], [title], [placeholder]');
        for (var i = 0; i < all.length; i++) {
            for (var j = 0; j < attrs.length; j++) {
                var v = all[i].getAttribute(attrs[j]);
                if (v && v.indexOf('GLPI') !== -1) {
                    all[i].setAttribute(attrs[j], v.replace(/GLPI/g, 'Vexrack IT'));
                }
            }
        }
    }

    // ---------- Declutter ----------

    function declutter() {
        // hide whole top-level menus by label text
        var labels = document.querySelectorAll('button.nav-link .menu-label, a.nav-link .menu-label');
        for (var i = 0; i < labels.length; i++) {
            var txt = (labels[i].textContent || '').trim();
            if (VX_CONFIG.hiddenMenus.indexOf(txt) !== -1) {
                var li = labels[i].closest('li.nav-item');
                if (li) {
                    li.style.display = 'none';
                }
            }
        }
        // hide individual dropdown items by href prefix
        var items = document.querySelectorAll('a.dropdown-item[href], a[href*="/front/"]');
        for (var k = 0; k < items.length; k++) {
            var href = items[k].getAttribute('href') || '';
            for (var h = 0; h < VX_CONFIG.hiddenHrefs.length; h++) {
                if (href.indexOf(VX_CONFIG.hiddenHrefs[h]) === 0) {
                    items[k].style.display = 'none';
                    break;
                }
            }
        }
    }

    // ---------- ServiceNow-style pinning ----------

    function loadPins() {
        try {
            var raw = localStorage.getItem(PIN_KEY);
            if (raw) {
                return JSON.parse(raw);
            }
        } catch (e) { /* ignore */ }
        return VX_CONFIG.defaultPins.slice();
    }

    function savePins(pins) {
        try {
            localStorage.setItem(PIN_KEY, JSON.stringify(pins));
        } catch (e) { /* ignore */ }
    }

    function isPinned(pins, href) {
        for (var i = 0; i < pins.length; i++) {
            if (pins[i].href === href) {
                return true;
            }
        }
        return false;
    }

    function itemLabel(a) {
        var span = a.querySelector('span.text-wrap') || a.querySelector('span:not(.ti)');
        var txt = span ? span.textContent : a.textContent;
        txt = txt.replace(/\s+/g, ' ').trim();
        // strip underline markup letters artifacts
        return txt.length > 40 ? txt.slice(0, 40) : txt;
    }

    function itemIcon(a) {
        var i = a.querySelector('i.ti:not(.vx-star)');
        if (!i) {
            return 'ti-pin';
        }
        var cls = (i.className.match(/ti-[a-z0-9-]+/i) || [])[0];
        return cls || 'ti-pin';
    }

    function renderPinBar(pins) {
        var nav = document.querySelector('#navbar-menu ul');
        if (!nav) {
            return;
        }
        var old = document.getElementById('vx-pinbar');
        if (old) {
            old.parentNode.removeChild(old);
        }
        var bar = document.createElement('li');
        bar.className = 'nav-item vx-pinbar';
        bar.id = 'vx-pinbar';

        var head = document.createElement('div');
        head.className = 'vx-pinbar-head';
        head.textContent = 'Pinned';
        bar.appendChild(head);

        for (var i = 0; i < pins.length; i++) {
            (function (pin) {
                var a = document.createElement('a');
                a.className = 'nav-link vx-pin';
                a.href = pin.href;
                var ic = document.createElement('i');
                ic.className = 'ti ' + pin.icon;
                ic.setAttribute('aria-hidden', 'true');
                a.appendChild(ic);
                var lbl = document.createElement('span');
                lbl.className = 'menu-label';
                lbl.textContent = pin.label;
                a.appendChild(lbl);
                var x = document.createElement('span');
                x.className = 'vx-unpin';
                x.textContent = '\u00d7';
                x.title = 'Unpin';
                x.addEventListener('click', function (ev) {
                    ev.preventDefault();
                    ev.stopPropagation();
                    var cur = loadPins().filter(function (p) { return p.href !== pin.href; });
                    savePins(cur);
                    refreshPins();
                });
                a.appendChild(x);
                bar.appendChild(a);
            })(pins[i]);
        }

        nav.insertBefore(bar, nav.firstChild);
    }

    function decorateItems(pins) {
        var items = document.querySelectorAll('a.dropdown-item[href*="/front/"]');
        for (var i = 0; i < items.length; i++) {
            (function (a) {
                if (a.querySelector('.vx-star')) {
                    return;
                }
                var href = a.getAttribute('href') || '';
                if (!href || href.charAt(0) !== '/') {
                    return;
                }
                var star = document.createElement('i');
                star.className = 'ti ti-pin vx-star' + (isPinned(pins, href) ? ' vx-starred' : '');
                star.title = 'Pin to sidebar';
                star.addEventListener('click', function (ev) {
                    ev.preventDefault();
                    ev.stopPropagation();
                    var cur = loadPins();
                    if (isPinned(cur, href)) {
                        cur = cur.filter(function (p) { return p.href !== href; });
                    } else {
                        cur.push({ href: href, label: itemLabel(a), icon: itemIcon(a) });
                    }
                    savePins(cur);
                    refreshPins();
                });
                a.insertBefore(star, a.firstChild);
            })(items[i]);
        }
    }

    function refreshPins() {
        var pins = loadPins();
        renderPinBar(pins);
        // update star states
        var stars = document.querySelectorAll('.vx-star');
        for (var i = 0; i < stars.length; i++) {
            var a = stars[i].closest('a');
            if (!a) {
                continue;
            }
            var href = a.getAttribute('href') || '';
            if (isPinned(pins, href)) {
                stars[i].classList.add('vx-starred');
            } else {
                stars[i].classList.remove('vx-starred');
            }
        }
    }

    function initWorkspace() {
        if (!document.getElementById('navbar-menu')) {
            return; // not the authenticated interface
        }
        declutter();
        var pins = loadPins();
        savePins(pins); // persist defaults on first run
        renderPinBar(pins);
        decorateItems(pins);
    }

    // ---------- boot ----------

    function run() {
        stripTitle();
        swapFavicon();
        relabelAuth();
        scrubText();
        scrubAttrs();
        initWorkspace();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', run);
    } else {
        run();
    }

    // GLPI navigates some screens without full reloads
    var lastTitle = document.title;
    new MutationObserver(function () {
        if (document.title !== lastTitle) {
            lastTitle = document.title;
            stripTitle();
        }
    }).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
})();
