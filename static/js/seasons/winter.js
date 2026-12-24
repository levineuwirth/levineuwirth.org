/* winter.js — Snowfall's decorations (site.yaml's winter season, a
   night over the dark theme), registered with the stage (engine: static/js/stage.js), which
   loads this file while either is worn and decides when they run:

   - snow falling, in three depths: far flakes fine and faint, middle
     ones soft clumps, near ones large and out of focus. Each depth is a
     tile of flakes drawn once and moved by the compositor (winter.css's
     animations), as Blood Moon's fog is, so falling costs no drawing.
     Scrolling moves each depth by its own share of the scroll, so the
     near snow passes faster than the far, and the snow falls heavier as
     the reader goes down; where the browser can, the compositor does
     both. The snow falls in the margins, outside the window the text
     is read in; on phones, faintly over everything.
   - a few crystals in the margins, six-armed and each its own, falling,
     drifting and turning, also by the compositor.
   - candlelight on the text: the headings lit, and the passage at the
     reader's line, the light passing on as they read (winter.css).
   - snowmen in the drift, one or two to a margin, each its own. They
     turn their heads to the pointer and greet it (a hat tipped, or a
     wave), throw snowballs at each other now and then, lob one at a
     pointer that lingers by one standing alone, and wobble when the
     page is flung; under reduce motion they stand still.
   - on Christmas Eve and Christmas Day, Santa's sleigh: a loop in from
     a margin's edge and out again, clear of the text and of whatever is
     in that margin, a wake of snow behind it; Rudolph's nose flares and
     the team hurries when the pointer comes near; the snowmen look up
     and wave. On Christmas morning, presents at the snowmen's feet.
   - on New Year's Eve, from the evening to the small hours, fireworks
     low over the drift in the margins, a flurry about midnight; the
     snowmen look up at them, and cheer at midnight.
   - snow lying at the window's foot, a drift drawn once, shallow in the
     text column and deeper at the sides, rising over the last stretch
     of the page as the fog does, each side sinking to a lip wherever
     anything in its margin stands in the way. None on phones.

   Under reduce motion the snow hangs still: a picture of falling snow,
   still under the scroll. */
(function () {
    'use strict';

    var stage = window.stage;
    if (!stage) return;
    var geo = stage.geo, ptr = stage.pointer;

    function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
    function smooth(a, b, v) { var t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }

    /* Seeded, so the snow is the same snow on every page. */
    function rng(str) {
        var h = 1779033703 ^ str.length;
        for (var i = 0; i < str.length; i++) { h = Math.imul(h ^ str.charCodeAt(i), 3432918353); h = (h << 13) | (h >>> 19); }
        return function () {
            h = Math.imul(h ^ (h >>> 16), 2246822507); h = Math.imul(h ^ (h >>> 13), 3266489909); h ^= h >>> 16;
            return (h >>> 0) / 4294967296;
        };
    }
    function between(r, a, b) { return a + (b - a) * r(); }

    /* The season's snow: white on the night, with no rim (a rim, slate
       under the white, is for snow against a bright sky). */
    var LOOKS = {
        winter: {
            flake: '246, 250, 255', rim: null,
            crystal: 'rgba(240, 247, 255, 0.92)', crystalRim: null, glow: 'rgba(200, 225, 255, 0.55)',
            ridges: [['#5d6f86', '#8698ae'], ['#8ea3ba', '#c3d1df'], ['#c8d6e4', '#f1f6fb']],
            edge: null, glitter: 'rgba(255, 255, 255, A)'
        }
    };

    /* ------------------------------------------------------------------
       The falling snow
    ------------------------------------------------------------------ */

    var TILE = 480;    /* CSS pixels; a tile repeats both ways */

    /* name, flakes per tile, the kind of flake, radius, alpha, and the
       share of the scroll it moves by. */
    var DEPTHS = [
        { name: 'far',  n: 95,  kind: 'grain', r: [1.0, 1.7], a: [0.25, 0.5], scroll: 0.12 },
        { name: 'mid',  n: 40,  kind: 'clump', r: [2.4, 3.8], a: [0.55, 0.85], scroll: 0.3 },
        { name: 'near', n: 11,  kind: 'blur',  r: [5.0, 8.5], a: [0.28, 0.45], scroll: 0.65 },
        /* Only on heavy days (the weather's amount over 1): more snow,
           between the middle and the near. */
        { name: 'thick', n: 48, kind: 'clump', r: [2.2, 3.6], a: [0.5, 0.8], scroll: 0.45, heavy: true }
    ];

    /* A tile is an SVG, not a canvas: a canvas can be a background only by
       being read back (toBlob), and a browser that resists fingerprinting
       (LibreWolf, Tor Browser) answers a readback with false pixels. */

    /* The gradient a puff is filled with, white at its heart; the puff
       sets how strong. */
    function softness(id, rgb, hard) {
        function stop(at, a) {
            return '<stop offset="' + at + '" stop-color="rgb(' + rgb + ')" stop-opacity="' + a + '"/>';
        }
        return '<radialGradient id="' + id + '">' + stop(0, 1) + stop(hard, 0.8) + stop(1, 0) + '</radialGradient>';
    }

    /* One soft round puff. */
    function puff(x, y, R, a, id) {
        return '<circle cx="' + x.toFixed(2) + '" cy="' + y.toFixed(2) + '" r="' + R.toFixed(2) +
            '" fill="url(#' + id + ')" fill-opacity="' + a.toFixed(3) + '"/>';
    }

    /* A flake as snow is seen falling: a grain far off; nearer, a clump
       of crystals stuck together, a little drawn out by its fall; close
       to the eye, a soft blur of several. */
    function flake(x, y, kind, rad, a, look, r) {
        var parts = kind === 'grain' ? 1 + (r() < 0.3 ? 1 : 0) : kind === 'clump' ? 3 + (r() * 4 | 0) : 4 + (r() * 5 | 0);
        var stretch = kind === 'clump' ? between(r, 1.0, 1.35) : 1;
        var bits = [];
        for (var i = 0; i < parts; i++) {
            var ang = r() * Math.PI * 2, d = i === 0 ? 0 : rad * between(r, 0.25, 0.7);
            bits.push([x + Math.cos(ang) * d, y + Math.sin(ang) * d * stretch,
                       rad * (i === 0 ? 0.75 : between(r, 0.35, 0.65))]);
        }
        var soft = kind === 'blur' ? 1.8 : 1.25;
        return (look.rim ? bits.map(function (b) { return puff(b[0], b[1], b[2] * soft * 1.12, a * 0.22, 'rim'); }) : [])
            .concat(bits.map(function (b) { return puff(b[0], b[1], b[2] * soft, a, 'flake'); })).join('');
    }

    /* A tile of one depth's flakes, as an object URL for a background.
       A flake near an edge is drawn again across it, so the tile wraps
       without a seam. */
    function tile(depth, look, seed) {
        var r = rng(seed + ':' + depth.name), flakes = '';
        for (var i = 0; i < depth.n; i++) {
            var x = r() * TILE, y = r() * TILE, rad = between(r, depth.r[0], depth.r[1]);
            var a = between(r, depth.a[0], depth.a[1]), reach = rad * 3;
            [-TILE, 0, TILE].forEach(function (ox) {
                [-TILE, 0, TILE].forEach(function (oy) {
                    var fx = x + ox, fy = y + oy;
                    if (fx < -reach || fx > TILE + reach || fy < -reach || fy > TILE + reach) return;
                    /* The same flake each time it is drawn across an edge. */
                    flakes += flake(fx, fy, depth.kind, rad, a, look, rng(seed + ':' + depth.name + ':' + i));
                });
            });
        }
        /* Far snow is hazed by the air between; none of it is a point. */
        var hard = depth.kind === 'grain' ? 0.2 : depth.kind === 'clump' ? 0.4 : 0.15;
        return URL.createObjectURL(new Blob([
            '<svg xmlns="http://www.w3.org/2000/svg" width="' + TILE + '" height="' + TILE + '"><defs>' +
            softness('flake', look.flake, hard) + (look.rim ? softness('rim', look.rim, 0.5) : '') +
            '</defs>' + flakes + '</svg>'
        ], { type: 'image/svg+xml' }));
    }

    /* Whether the browser runs animations on the scroll (scroll-driven
       animations): then the scroll's share of each depth's motion, and
       the snow growing heavier, are winter.css's and the compositor's,
       and nothing here runs as the page moves. Elsewhere they are set
       here, a frame behind the scroll. */
    var SCROLL_DRIVEN = !!(window.CSS && CSS.supports && CSS.supports('animation-timeline: scroll()'));

    /* ------------------------------------------------------------------
       The weather by the calendar: how much snow falls (1 an ordinary
       day), and how warm the candlelight on the text is. Lighter in the
       first week of December, building to the heaviest the week before
       Christmas; on Christmas Eve a hush, a few flakes and the candles
       warmer; fresh snow on Christmas Day, then moderate; light on New
       Year's Eve. Read once, when the season starts.
    ------------------------------------------------------------------ */

    function weather(now) {
        var m = now.getMonth(), d = now.getDate();
        /* Days from the first of December; January runs on from 31. */
        var day = m === 11 ? d - 1 : m === 0 ? 30 + d : d - 31;
        function ramp(a, b, from, to) { return a + (b - a) * clamp((day - from) / (to - from), 0, 1); }
        if (day < 0)    return { amount: 1.0,  glow: null };               /* late November, as it began */
        if (day < 7)    return { amount: 0.9,  glow: null };               /* Dec 1-7, lighter */
        if (day < 20)   return { amount: ramp(0.9, 1.35, 7, 19), glow: null };
        if (day < 23)   return { amount: 1.35, glow: null };               /* Dec 21-23, the heaviest */
        if (day === 23) return { amount: 0.16, glow: 0.62 };              /* Christmas Eve, a hush */
        if (day === 24) return { amount: 1.0,  glow: 0.52 };              /* Christmas Day */
        if (day < 30)   return { amount: 0.9,  glow: null };               /* Dec 26-30 */
        if (day === 30) return { amount: 0.45, glow: null };               /* New Year's Eve */
        return { amount: 0.9, glow: null };                                /* to Epiphany */
    }

    /* How much of each depth the column leaves where there are no
       margins (phones): the far flakes faintly, the near ones none. */
    var NARROW = { far: 0.3, mid: 0.12, near: 0, thick: 0.1 };

    function makeSnow(season) {
        var look = LOOKS[season];
        return {
            season: season,
            mount: function (ctx) {
                this.el = document.createElement('div');
                this.el.className = 'winter-snow';
                ctx.layer.appendChild(this.el);
                this.still = ctx.still;
                var w = weather(new Date());
                this.amount = w.amount;
                this.el.style.setProperty('--snow-amount', w.amount.toFixed(2));
                if (w.glow !== null) document.body.style.setProperty('--glow-a', w.glow);
                this.glowSet = w.glow !== null;
                var urls = this.urls = {};
                DEPTHS.forEach(function (d) {
                    if (!d.heavy || w.amount > 1) urls[d.name] = tile(d, look, season);
                });
                this.depths = []; this.key = ''; this.heavy = null; this.range = null;
            },
            /* The snow falls in the margins, outside the window the text is
               read in: each depth is drawn in a box over each margin, which
               the browser clips for nothing (a mask over the column cost a
               composite of each whole depth every frame). Without margins,
               one box over the whole screen, fainter. */
            layout: function () {
                var self = this, wide = geo.margins;
                var boxes = wide ? [[0, Math.max(0, geo.bodyL - 12)], [geo.bodyR + 12, geo.vw]] : [[0, geo.vw]];
                var key = boxes.map(function (b) { return Math.round(b[0]) + '-' + Math.round(b[1]); }).join() + wide;
                this.el.style.setProperty('--snow-tile', TILE + 'px');
                if (key !== this.key) {
                    this.key = key;
                    this.el.textContent = '';
                    this.depths = [];
                    DEPTHS.forEach(function (d) {
                        var k = wide ? 1 : NARROW[d.name];
                        if (!k || (d.heavy && self.amount <= 1)) return;
                        boxes.forEach(function (b) {
                            if (b[1] - b[0] < 8) return;
                            /* box: the clip; depth: moved by the scroll; sway:
                               the wind; fall: the tile, falling. */
                            var box = document.createElement('div'), depth = document.createElement('div'),
                                sway = document.createElement('div'), fall = document.createElement('div');
                            box.className = 'winter-box winter-box--' + d.name;
                            box.style.left = b[0] + 'px';
                            box.style.width = (b[1] - b[0]) + 'px';
                            box.style.setProperty('--k', k);
                            depth.className = 'winter-depth';
                            sway.className = 'winter-sway';
                            fall.className = 'winter-fall';
                            fall.style.backgroundImage = 'url(' + self.urls[d.name] + ')';
                            sway.appendChild(fall); depth.appendChild(sway); box.appendChild(depth);
                            self.el.appendChild(box);
                            self.depths.push({ d: d, el: depth, box: box, at: null });
                        });
                    });
                    this.range = null;
                }
                this.scrolled();
            },
            frame: function (dt, t, moved) {
                if (moved) this.scrolled();
                return stage.REST;
            },
            /* With scroll-driven animations, only how many tiles each depth
               passes over the page's length (its iterations) is set here,
               when that length changes. Without, the motion itself. */
            scrolled: function () {
                var max = Math.max(0, document.documentElement.scrollHeight - geo.vh);
                if (SCROLL_DRIVEN) {
                    if (max === this.range) return;
                    this.range = max;
                    this.depths.forEach(function (l) {
                        l.el.style.setProperty('--snow-passes', Math.max(0.001, max * l.d.scroll / TILE).toFixed(3));
                    });
                    return;
                }
                if (this.still) return;        /* under reduce motion, still */
                var y = window.scrollY;
                this.depths.forEach(function (l) {
                    var at = Math.round(-((y * l.d.scroll) % TILE) * 2) / 2;
                    if (at !== l.at) { l.el.style.transform = 'translate3d(0,' + at + 'px,0)'; l.at = at; }
                });
                var h = geo.scrollable ? smooth(0, 1, geo.progress).toFixed(2) : '0.3';
                if (h !== this.heavy) { this.el.style.setProperty('--snow-heavy', h); this.heavy = h; }
            },
            unmount: function () {
                if (this.glowSet) document.body.style.removeProperty('--glow-a');
                var urls = this.urls;
                Object.keys(urls).forEach(function (k) { URL.revokeObjectURL(urls[k]); });
                this.el.remove();
            }
        };
    }

    /* ------------------------------------------------------------------
       The crystals: stellar dendrites, each grown from one arm's pattern
       (where its branches leave, how long they run) repeated six times,
       as a crystal grows the same on each arm because each arm met the
       same air. Some are plates, a hexagon with short arms.
    ------------------------------------------------------------------ */

    function crystalCanvas(R, look, r, dpr) {
        var S = Math.ceil(R * 2 + 8), c = document.createElement('canvas');
        c.width = c.height = Math.round(S * dpr);
        c.style.width = c.style.height = S + 'px';
        var ctx = c.getContext('2d');
        ctx.scale(dpr, dpr);
        ctx.translate(S / 2, S / 2);
        var plate = r() < 0.3, arm = [];
        var n = plate ? 1 : 2 + (r() * 3 | 0);
        for (var i = 0; i < n; i++) {
            var t = plate ? 0.8 : between(r, 0.3, 0.85);
            arm.push({ t: t, len: R * (plate ? 0.22 : between(r, 0.18, 0.42) * (1.15 - t)),
                       sub: !plate && r() < 0.4 });
        }
        function path() {
            ctx.beginPath();
            for (var k = 0; k < 6; k++) {
                var a = k * Math.PI / 3, ca = Math.cos(a), sa = Math.sin(a);
                ctx.moveTo(0, 0); ctx.lineTo(ca * R, sa * R);
                arm.forEach(function (b) {
                    var bx = ca * R * b.t, by = sa * R * b.t;
                    [-1, 1].forEach(function (side) {
                        var ba = a + side * Math.PI / 3;
                        var ex = bx + Math.cos(ba) * b.len, ey = by + Math.sin(ba) * b.len;
                        ctx.moveTo(bx, by); ctx.lineTo(ex, ey);
                        if (b.sub) {
                            var mx = (bx + ex) / 2, my = (by + ey) / 2, sl = b.len * 0.4;
                            ctx.moveTo(mx, my); ctx.lineTo(mx + Math.cos(a) * sl, my + Math.sin(a) * sl);
                        }
                    });
                });
            }
            if (plate) {
                for (var h = 0; h <= 6; h++) {
                    var ha = h * Math.PI / 3, px = Math.cos(ha) * R * 0.5, py = Math.sin(ha) * R * 0.5;
                    if (h === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
                }
            }
        }
        ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        var w = Math.max(0.9, R * 0.075);
        if (look.crystalRim) {
            ctx.strokeStyle = look.crystalRim; ctx.lineWidth = w + 1.6;
            path(); ctx.stroke();
        }
        if (look.glow) { ctx.shadowColor = look.glow; ctx.shadowBlur = R * 0.35; }
        ctx.strokeStyle = look.crystal; ctx.lineWidth = w;
        path(); ctx.stroke();
        if (plate) {
            ctx.shadowBlur = 0;
            ctx.fillStyle = look.crystal.replace(/[\d.]+\)$/, '0.18)');
            ctx.fill();
        }
        return c;
    }

    function makeCrystals(season) {
        var look = LOOKS[season];
        return {
            season: season,
            mount: function (ctx) {
                this.el = document.createElement('div');
                this.el.className = 'winter-crystals';
                ctx.layer.appendChild(this.el);
                this.key = '';
            },
            /* A few in each margin, by its width; none where there are
               no margins. */
            layout: function () {
                var key = [geo.vw, Math.round(geo.bodyL), Math.round(geo.bodyR), geo.dpr, geo.margins].join();
                if (key === this.key) return;
                this.key = key;
                this.el.textContent = '';
                if (!geo.margins) return;
                var r = rng(season + ':crystals'), self = this;
                [[8, geo.bodyL - 24], [geo.bodyR + 24, geo.vw - 8]].forEach(function (span) {
                    var room = span[1] - span[0];
                    if (room < 60) return;
                    /* As many as the day's weather brings; on a still day, few. */
                    var n = Math.round(clamp(room / 110, 1, 5) * clamp(weather(new Date()).amount, 0.2, 1.3));
                    for (var i = 0; i < n; i++) {
                        var R = between(r, 7, 14), cv = crystalCanvas(R, look, r, geo.dpr);
                        var drop = document.createElement('div'), fall = document.createElement('div'),
                            sway = document.createElement('div');
                        drop.className = 'winter-crystal';
                        fall.className = 'winter-crystal-fall';
                        sway.className = 'winter-crystal-sway';
                        cv.className = 'winter-crystal-spin';
                        drop.style.left = (span[0] + room * (i + between(r, 0.15, 0.85)) / n - R) + 'px';
                        var dur = between(r, 17, 30);
                        fall.style.animationDuration = dur.toFixed(1) + 's';
                        fall.style.animationDelay = (-between(r, 0, dur)).toFixed(1) + 's';
                        fall.style.setProperty('--rest', Math.round(between(r, 0.05, 0.9) * geo.vh) + 'px');
                        sway.style.animationDuration = between(r, 3.5, 6.5).toFixed(1) + 's';
                        cv.style.animationDuration = between(r, 9, 22).toFixed(1) + 's';
                        if (r() < 0.5) cv.style.animationDirection = 'reverse';
                        sway.appendChild(cv);
                        fall.appendChild(sway);
                        drop.appendChild(fall);
                        self.el.appendChild(drop);
                    }
                });
            },
            frame: function () { return stage.REST; },
            unmount: function () { this.el.remove(); }
        };
    }

    /* ------------------------------------------------------------------
       The drift at the window's foot: three ridges of value noise, far
       to near, each lit from above and shaded toward its foot, shallow
       over the text column and deeper toward the sides.
    ------------------------------------------------------------------ */

    /* In two canvases, so what stands in the snow can stand in it: the
       far and middle ridges behind, the near one in front. */
    function driftCanvas(W, H, L, R, dpr, look) {
        var r = rng('winter:drift');
        function sheet() {
            var c = document.createElement('canvas');
            c.width = Math.round(W * dpr); c.height = Math.round(H * dpr);
            var x = c.getContext('2d');
            x.scale(dpr, dpr);
            return x;
        }
        var back = sheet(), front = sheet(), ctx;
        var knots = [];
        for (var i = 0; i < 40; i++) knots.push(r());
        function noise(x, f, o) {
            var p = x * f + o, i0 = Math.floor(p), t = p - i0, u = t * t * (3 - 2 * t);
            return knots[i0 % 40] * (1 - u) + knots[(i0 + 1) % 40] * u;
        }
        /* How deep the snow may lie here: low in the text column. */
        function room(x) {
            var side = x < (L + R) / 2 ? smooth(L + 40, L - 160, x) * (0.55 + 0.45 * smooth(L, 0, x))
                                       : smooth(R - 40, R + 160, x) * (0.55 + 0.45 * smooth(R, W, x));
            return 0.05 + 0.95 * side;
        }
        [[0.95, 0.004, 3], [0.8, 0.007, 11], [0.62, 0.011, 23]].forEach(function (ridge, k) {
            ctx = k < 2 ? back : front;
            ctx.beginPath();
            ctx.moveTo(0, H);
            for (var x = 0; x <= W; x += 6) {
                var n = noise(x, ridge[1], ridge[2]) * 0.6 + noise(x, ridge[1] * 3.1, ridge[2] + 5) * 0.4;
                ctx.lineTo(x, H - H * ridge[0] * room(x) * (0.45 + 0.55 * n));
            }
            ctx.lineTo(W, H);
            ctx.closePath();
            var g = ctx.createLinearGradient(0, 0, 0, H);
            g.addColorStop(0, look.ridges[k][1]);
            g.addColorStop(1, look.ridges[k][0]);
            ctx.fillStyle = g;
            ctx.fill();
            if (look.edge) { ctx.strokeStyle = look.edge; ctx.lineWidth = 1; ctx.stroke(); }
        });
        /* A glitter on the nearest snow. */
        for (var k = 0; k < W / 9; k++) {
            var gx = r() * W, gy = H - r() * H * 0.5 * room(gx);
            ctx.fillStyle = look.glitter.replace('A', between(r, 0.3, 0.9).toFixed(2));
            ctx.fillRect(gx, gy, 1, 1);
        }
        /* How high the nearest ridge stands at x, for what stands on it. */
        function near(x) {
            var n = noise(x, 0.011, 23) * 0.6 + noise(x, 0.011 * 3.1, 28) * 0.4;
            return H * 0.62 * room(x) * (0.45 + 0.55 * n);
        }
        return { back: back.canvas, front: front.canvas, near: near };
    }

    /* ------------------------------------------------------------------
       Snowmen, standing in the drift: three balls of snow, shaded from
       the upper left, coal for eyes, mouth and buttons, a carrot, arms of
       twigs grown as the logo's hand grows them, a scarf (holly, lamp-
       light or fir), and now and then a hat. Each is its own, from its
       seed, drawn once, in parts that move by CSS: the arms about the
       shoulders, the head about the neck, the hat about its brim.
    ------------------------------------------------------------------ */

    var SCARVES = [['#a8282d', '#d9534f'], ['#c98532', '#ecb866'], ['#2f6a45', '#4f9065']];

    function snowmanParts(h, faces, r, dpr) {
        var W = Math.ceil(h * 1.15);
        function sheet() {
            var c = document.createElement('canvas');
            c.width = Math.round(W * dpr); c.height = Math.round(h * dpr);
            c.style.width = W + 'px'; c.style.height = h + 'px';
            var ctx = c.getContext('2d');
            ctx.scale(dpr, dpr);
            return { c: c, ctx: ctx };
        }
        var hat = r() < 0.4 ? 'top' : r() < 0.5 ? 'beanie' : null;
        /* The stack's height in units, from the foot to the head's crown
           (3.31) and the hat above it, with a little air; the unit is
           then what makes it fit the canvas. */
        var unit = h / (3.31 + (hat === 'top' ? 0.92 : hat === 'beanie' ? 0.68 : 0) + 0.06);
        var R1 = unit * 0.92, R2 = R1 * 0.72, R3 = R1 * 0.5, cx = W / 2;
        var c1 = h - R1 * 0.8, c2 = c1 - R1 * 0.82 - R2 * 0.7, c3 = c2 - R2 * 0.78 - R3 * 0.82;
        var scarf = SCARVES[(r() * SCARVES.length) | 0];
        var out = { W: W, h: h, parts: {}, pivots: {}, hands: {}, chest: { x: cx, y: c2 } };

        function ball(ctx, y, R) {
            var g = ctx.createRadialGradient(cx - R * 0.35, y - R * 0.4, R * 0.1, cx, y, R * 1.05);
            /* The drift's own snow by night: its near ridge's white at
               the lit shoulder, its middle ridge's blue toward the shade. */
            g.addColorStop(0, '#eef3f8'); g.addColorStop(0.55, '#c9d6e3'); g.addColorStop(1, '#8597ad');
            ctx.fillStyle = g;
            ctx.beginPath(); ctx.ellipse(cx, y, R * between(r, 1.0, 1.06), R, 0, 0, Math.PI * 2); ctx.fill();
        }
        /* Arms: a stick pushed into the middle ball, an upper arm thick at
           the shoulder, a bend at the elbow, a thinner forearm, a hand of
           three twigs, now and then a twig off the upper arm, and snow
           along the top of the stick. Each arm finds its own angle, from
           a little below level to raised; the hand is where the fingers
           start. Up, for the right arm, is a smaller angle; for the left,
           a larger. */
        function stick(ctx, x, y, a, len, w, bend) {
            var ex = x + Math.cos(a) * len, ey = y + Math.sin(a) * len;
            var mx = (x + ex) / 2 - Math.sin(a) * bend, my = (y + ey) / 2 + Math.cos(a) * bend;
            ctx.lineWidth = w;
            ctx.beginPath(); ctx.moveTo(x, y); ctx.quadraticCurveTo(mx, my, ex, ey); ctx.stroke();
            return { x: ex, y: ey, mx: mx, my: my };
        }
        [['L', -1], ['R', 1]].forEach(function (arm) {
            var sh = sheet(), side = arm[1], ctx = sh.ctx;
            ctx.lineCap = 'round'; ctx.lineJoin = 'round';
            var up = between(r, -0.15, 0.55);                       /* radians above level */
            var a0 = side > 0 ? -up : Math.PI + up;
            var elbow = between(r, -0.1, 0.5) * (side > 0 ? -1 : 1);
            var w0 = Math.max(1.8, h * 0.028);
            var at = { x: cx + side * R2 * 0.62, y: c2 - R2 * 0.12 };
            ctx.strokeStyle = '#5a4632';
            var e = stick(ctx, at.x, at.y, a0, R1 * between(r, 0.7, 0.85), w0, between(r, -1.5, 1.5));
            var a1 = a0 + elbow, hand = stick(ctx, e.x, e.y, a1, R1 * between(r, 0.5, 0.65), w0 * 0.72, between(r, -1.2, 1.2));
            if (r() < 0.55) {
                var tx = at.x + (e.x - at.x) * 0.55, ty = at.y + (e.y - at.y) * 0.55;
                stick(ctx, tx, ty, a0 - side * between(r, 0.6, 0.9), R1 * between(r, 0.2, 0.3), w0 * 0.5, 0);
            }
            [-0.55, 0.05, 0.6].forEach(function (f) {
                stick(ctx, hand.x, hand.y, a1 + f * side, R1 * between(r, 0.16, 0.26), w0 * 0.45, between(r, -0.5, 0.5));
            });
            /* Snow lying along the top of the upper arm and forearm. */
            ctx.strokeStyle = 'rgba(232, 240, 248, 0.85)';
            ctx.lineWidth = w0 * 0.42;
            ctx.beginPath();
            ctx.moveTo(at.x + side * w0 * 1.5, at.y - w0 * 0.45);
            ctx.quadraticCurveTo(e.mx, e.my - w0 * 0.45, e.x, e.y - w0 * 0.45);
            ctx.quadraticCurveTo(hand.mx, hand.my - w0 * 0.4, hand.x - Math.cos(a1) * w0, hand.y - w0 * 0.4);
            ctx.stroke();
            out.hands[arm[0]] = hand;
            out.parts['arm' + arm[0]] = sh.c;
            out.pivots['arm' + arm[0]] = at;
        });
        /* The body: two balls, the scarf and its tail, the buttons. Its
           foot is under the near ridge, which stands in front of it. */
        var b = sheet(), ctx = b.ctx;
        ball(ctx, c1, R1);
        ball(ctx, c2, R2);
        ctx.fillStyle = scarf[0];
        ctx.beginPath(); ctx.ellipse(cx, c2 - R2 * 0.82, R3 * 1.08, R3 * 0.32, 0, 0, Math.PI * 2); ctx.fill();
        var tx = cx + (faces > 0 ? -1 : 1) * R3 * 0.5;
        ctx.beginPath();
        ctx.moveTo(tx - R3 * 0.18, c2 - R2 * 0.8);
        ctx.lineTo(tx + R3 * 0.18, c2 - R2 * 0.8);
        ctx.lineTo(tx + R3 * 0.25 * (faces > 0 ? -1 : 1) + R3 * 0.12, c2 + R2 * 0.15);
        ctx.lineTo(tx + R3 * 0.25 * (faces > 0 ? -1 : 1) - R3 * 0.2, c2 + R2 * 0.12);
        ctx.closePath(); ctx.fill();
        ctx.strokeStyle = scarf[1]; ctx.lineWidth = Math.max(1, h * 0.012);
        ctx.beginPath(); ctx.moveTo(cx - R3, c2 - R2 * 0.82); ctx.lineTo(cx + R3, c2 - R2 * 0.82); ctx.stroke();
        ctx.fillStyle = '#1b1d22';
        [-0.45, -0.05, 0.35].forEach(function (y) {
            ctx.beginPath(); ctx.arc(cx, c2 + y * R2, Math.max(1, R2 * 0.08), 0, Math.PI * 2); ctx.fill();
        });
        out.parts.body = b.c;
        /* The head: a coal smile and the carrot toward the text; the eyes
           on a sheet of their own, which blinks. */
        var hd = sheet(); ctx = hd.ctx;
        ball(ctx, c3, R3);
        var look = faces * R3 * 0.15, ey = sheet();
        ey.ctx.fillStyle = '#1b1d22';
        [[-0.35, -0.2], [0.35, -0.2]].forEach(function (e) {
            ey.ctx.beginPath(); ey.ctx.arc(cx + e[0] * R3 + look, c3 + e[1] * R3, Math.max(1, R3 * 0.1), 0, Math.PI * 2); ey.ctx.fill();
        });
        out.parts.eyes = ey.c;
        out.pivots.eyes = { x: cx, y: c3 - R3 * 0.2 };
        ctx.fillStyle = '#1b1d22';
        for (var m = -2; m <= 2; m++) {
            var ma = Math.PI / 2 + m * 0.32;
            ctx.beginPath();
            ctx.arc(cx + look + Math.cos(ma) * R3 * 0.48, c3 + R3 * 0.02 + Math.sin(ma) * R3 * 0.42, Math.max(0.7, R3 * 0.06), 0, Math.PI * 2);
            ctx.fill();
        }
        ctx.fillStyle = '#e07a2e';
        ctx.beginPath();
        ctx.moveTo(cx + look, c3 - R3 * 0.08);
        ctx.lineTo(cx + look + faces * R3 * 0.9, c3 + R3 * 0.04);
        ctx.lineTo(cx + look, c3 + R3 * 0.12);
        ctx.closePath(); ctx.fill();
        out.parts.head = hd.c;
        out.pivots.head = { x: cx, y: c3 + R3 * 0.85 };
        /* The hat. */
        if (hat) {
            var ht = sheet(); ctx = ht.ctx;
            if (hat === 'top') {
                ctx.fillStyle = '#17181c';
                ctx.fillRect(cx - R3 * 1.05, c3 - R3 * 0.85, R3 * 2.1, R3 * 0.18);
                ctx.fillRect(cx - R3 * 0.68, c3 - R3 * 0.85 - R3 * 1.1, R3 * 1.36, R3 * 1.12);
                ctx.fillStyle = scarf[0];
                ctx.fillRect(cx - R3 * 0.68, c3 - R3 * 0.98, R3 * 1.36, R3 * 0.16);
            } else {
                ctx.fillStyle = scarf[0];
                ctx.beginPath(); ctx.ellipse(cx, c3 - R3 * 0.55, R3 * 0.95, R3 * 0.62, 0, Math.PI, 0); ctx.fill();
                ctx.fillStyle = scarf[1]; ctx.fillRect(cx - R3 * 0.98, c3 - R3 * 0.62, R3 * 1.96, R3 * 0.2);
                ctx.fillStyle = '#f2f5f9';
                ctx.beginPath(); ctx.arc(cx, c3 - R3 * 1.2, R3 * 0.22, 0, Math.PI * 2); ctx.fill();
            }
            out.parts.hat = ht.c;
            out.pivots.hat = { x: cx, y: c3 - R3 * 0.8 };
        }
        return out;
    }

    /* Play a CSS animation class on an element once. */
    function play(el, cls, ms) {
        el.classList.remove(cls);
        requestAnimationFrame(function () {
            el.classList.add(cls);
            setTimeout(function () { el.classList.remove(cls); }, ms);
        });
    }

    /* A snowball's flight, a parabola from a to b over dur seconds, then
       a burst of snow where it lands; drawn in its own sprite (stage.js),
       cleared whole each time. step(t) answers whether it still flies. */
    function snowball(layer, a, b, dur, seed) {
        var r = rng('winter:ball:' + seed), bits = [];
        for (var i = 0; i < 9; i++) {
            var ang = -Math.PI * between(r, 0.05, 0.95), sp = between(r, 40, 110);
            bits.push([Math.cos(ang) * sp, Math.sin(ang) * sp, between(r, 1, 2.2)]);
        }
        var lift = 36 + Math.hypot(b.x - a.x, b.y - a.y) * 0.25;
        var box = { l: Math.min(a.x, b.x) - 40, t: Math.min(a.y, b.y) - lift - 40 };
        box.w = Math.abs(b.x - a.x) + 80; box.h = Math.abs(b.y - a.y) + lift + 80;
        return {
            sprite: stage.sprite(layer), t0: null,
            step: function (t) {
                if (this.t0 === null) this.t0 = t;
                var u = (t - this.t0) / dur;
                if (u > 1.5) { this.sprite.remove(); return false; }
                this.sprite.draw(box.l, box.t, box.w, box.h, function (c) {
                    if (u < 1) {
                        var x = a.x + (b.x - a.x) * u, y = a.y + (b.y - a.y) * u - lift * 4 * u * (1 - u);
                        var g = c.createRadialGradient(x - 1.5, y - 1.5, 0.5, x, y, 5);
                        g.addColorStop(0, '#ffffff'); g.addColorStop(1, '#a9bbcf');
                        c.fillStyle = g;
                        c.beginPath(); c.arc(x, y, 4.6, 0, Math.PI * 2); c.fill();
                    } else {
                        var s = (u - 1) * dur, fade = Math.max(0, 1 - (u - 1) / 0.5);
                        c.fillStyle = 'rgba(240, 246, 252, ' + fade.toFixed(2) + ')';
                        bits.forEach(function (p) {
                            c.beginPath();
                            c.arc(b.x + p[0] * s, b.y + p[1] * s + 260 * s * s, p[2], 0, Math.PI * 2);
                            c.fill();
                        });
                    }
                });
                return true;
            }
        };
    }

    function makeDrift(season) {
        var look = LOOKS[season];
        return {
            season: season,
            mount: function (ctx) {
                this.el = document.createElement('div');
                this.el.className = 'winter-drift';
                ctx.layer.appendChild(this.el);
                this.layer = ctx.layer;
                this.still = ctx.still;
                this.key = '';
                this.balls = []; this.timers = []; this.thrown = 0;
                this.schedule();
            },
            /* Two halves, parted in the middle of the text column (where
               the snow is shallowest), so each side sinks on its own. */
            layout: function () {
                /* Without margins (phones) the snow would lie over the text
                   and the contents bar: none. */
                this.el.hidden = !geo.margins;
                if (!geo.margins) return;
                var W = geo.vw, H = Math.round(clamp(geo.vh * 0.16, 80, 180));
                var key = [W, H, Math.round(geo.bodyL), Math.round(geo.bodyR), geo.dpr].join();
                if (key === this.key) return;
                this.key = key;
                var drawn = driftCanvas(W, H, geo.bodyL, geo.bodyR, geo.dpr, look);
                var mid = Math.round((geo.bodyL + geo.bodyR) / 2), self = this;
                this.el.textContent = '';
                this.el.style.height = H + 'px';
                function cut(whole, span) {
                    var half = document.createElement('div'), c = document.createElement('canvas');
                    half.className = 'winter-drift-half';
                    half.style.left = span[0] + 'px';
                    half.style.width = (span[1] - span[0]) + 'px';
                    c.width = Math.round((span[1] - span[0]) * geo.dpr); c.height = whole.height;
                    c.style.width = (span[1] - span[0]) + 'px'; c.style.height = H + 'px';
                    c.getContext('2d').drawImage(whole, -Math.round(span[0] * geo.dpr), 0);
                    half.appendChild(c);
                    self.el.appendChild(half);
                    return half;
                }
                /* The back ridges, then the snowmen, then the near ridge. */
                var spans = [[0, mid], [mid, W]];
                this.halves = spans.map(function (span) {
                    return { el: cut(drawn.back, span), front: null, l: span[0], r: span[1], k: null };
                });
                this.H = H;
                this.plant(drawn.near, H);
                this.halves.forEach(function (h, i) { h.front = cut(drawn.front, spans[i]); });
            },
            /* Snowmen in each margin wide enough for one, two where it is
               wide; each faces the text. Each is a box (riding its half)
               holding a body (that wobbles) holding its parts. */
            plant: function (near, H) {
                var r = rng('winter:snowmen'), self = this, sh = Math.round(clamp(H * 0.58, 50, 104));
                var box = document.createElement('div');
                box.className = 'winter-snowmen';
                this.el.appendChild(box);
                this.snowmen = [];
                [[16, geo.bodyL - 28, 1], [geo.bodyR + 28, geo.vw - 16, -1]].forEach(function (span, side) {
                    var room = span[1] - span[0], n = room > 420 ? 2 : room > sh * 1.3 ? 1 : 0;
                    for (var i = 0; i < n; i++) {
                        var x = span[0] + room * (n === 1 ? between(r, 0.3, 0.6) : (i ? between(r, 0.62, 0.8) : between(r, 0.18, 0.36)));
                        var made = snowmanParts(sh, span[2], r, geo.dpr);
                        /* Its foot sunk under the near ridge's top. */
                        var ridge = near(x), stand = ridge - sh * 0.16;
                        var el = document.createElement('div'), body = document.createElement('div'), part = {};
                        el.className = 'winter-snowman';
                        el.style.left = Math.round(x - made.W / 2) + 'px';
                        el.style.bottom = Math.round(stand) + 'px';
                        el.style.width = made.W + 'px'; el.style.height = sh + 'px';
                        body.className = 'winter-snowman-body';
                        /* Each breathes, sways its arms and blinks at its own pace. */
                        body.style.setProperty('--idle-dur', between(r, 5, 7.5).toFixed(1) + 's');
                        body.style.setProperty('--idle-delay', (-between(r, 0, 7)).toFixed(1) + 's');
                        var head = document.createElement('div');
                        head.className = 'winter-sm winter-sm-headgroup';
                        head.style.width = made.W + 'px'; head.style.height = sh + 'px';
                        head.style.transformOrigin = made.pivots.head.x + 'px ' + made.pivots.head.y + 'px';
                        ['armL', 'armR', 'body', 'head', 'eyes', 'hat'].forEach(function (name) {
                            var cv = made.parts[name];
                            if (!cv) return;
                            cv.className = 'winter-sm winter-sm-' + name.replace(/[LR]$/, '');
                            var pv = made.pivots[name];
                            if (pv && name !== 'head') cv.style.transformOrigin = pv.x + 'px ' + pv.y + 'px';
                            /* Which way raises an arm: the left turns clockwise. */
                            if (name === 'armL') cv.style.setProperty('--lift', 1);
                            if (name === 'armR') cv.style.setProperty('--lift', -1);
                            if (name === 'armL' || name === 'armR') {
                                cv.style.setProperty('--idle-dur', between(r, 3.5, 6).toFixed(1) + 's');
                                cv.style.setProperty('--idle-delay', (-between(r, 0, 6)).toFixed(1) + 's');
                            }
                            if (name === 'eyes') {
                                cv.style.setProperty('--idle-dur', between(r, 4.5, 8).toFixed(1) + 's');
                                cv.style.setProperty('--idle-delay', (-between(r, 0, 8)).toFixed(1) + 's');
                            }
                            (name === 'head' || name === 'eyes' || name === 'hat' ? head : body).appendChild(cv);
                            if (name === 'head') body.appendChild(head);
                            part[name] = cv;
                        });
                        part.headgroup = head;
                        el.appendChild(body);
                        /* On Christmas morning, presents in the snow at its feet. */
                        if (christmasDay(new Date())) {
                            var gifts = presentsCanvas(made.W, sh, r, geo.dpr);
                            gifts.className = 'winter-presents';
                            gifts.style.bottom = Math.round(sh * 0.13) + 'px';
                            el.appendChild(gifts);
                        }
                        box.appendChild(el);
                        self.snowmen.push({ el: el, body: body, part: part, made: made, side: side,
                                            half: self.halves[side], l: x - made.W / 2, r: x + made.W / 2,
                                            stand: stand, ridge: ridge, h: sh, at: null, hidden: true, top: geo.vh,
                                            near: false, nearAt: 0, looked: null, lobbed: -1e9 });
                    }
                });
            },
            /* How much of each half shows: a third at the top of the page,
               all of it at the end; but where anything of the page's stands
               in that half's band of the margin (the contents, a note, the
               footer's links), only a lip, so the snow never lies over it. */
            frame: function (dt, t) {
                if (!geo.margins || !this.halves) return stage.REST;
                var H = this.H, d = geo.scrollable ? smooth(0.55, 1, geo.progress) : 0.4;
                var full = H * (0.38 + 0.62 * d), lip = Math.min(16, H * 0.15), foot = this.footText();
                this.halves.forEach(function (h) {
                    var show = full, top = geo.vh - show;
                    var l = h.l === 0 ? 4 : geo.bodyR + 12, r = h.l === 0 ? geo.bodyL - 12 : geo.vw - 4;
                    if (stage.rectBlocked(l, top, r, geo.vh - 4)) show = lip;
                    /* The footer spans the page, so the grid takes it for
                       empty: the snow stops below its lowest line of text. */
                    if (foot < geo.vh) show = Math.min(show, Math.max(lip, geo.vh - foot - 6));
                    /* Squashed toward the window's foot, so even a lip is a
                       band of snow along it, not the tops of the far ridges. */
                    var k = (Math.round(show) / H).toFixed(3);
                    if (k !== h.k) { h.el.style.transform = h.front.style.transform = 'scaleY(' + k + ')'; h.k = k; }
                });
                /* Each snowman rides its half as it sinks, and goes down out
                   of sight where anything of the page's stands where it
                   would, so it never stands over anything. */
                (this.snowmen || []).forEach(function (m) {
                    /* The ridge it stands in sinks by (1 - k) of its height;
                       it sinks with it, its foot as deep in the snow. */
                    var k = +m.half.k, base = m.ridge * k - m.h * 0.16, top = geo.vh - base - m.h;
                    var hide = stage.rectBlocked(m.l, top, m.r, geo.vh - 4) || (foot < geo.vh && foot > top);
                    var y = Math.round(hide ? m.stand + m.h + 8 : m.ridge * (1 - k));
                    if (y !== m.at) { m.el.style.transform = 'translateY(' + y + 'px)'; m.at = y; }
                    m.hidden = hide;
                    m.top = geo.vh - m.stand - m.h + y;
                });
                return this.life(t);
            },

            /* ----------------------------------------------------------
               Their life, as the bats had theirs. Idle, nothing runs: a
               timer now and then starts a snowball fight between two that
               share a margin. A snowman turns its head to the pointer when
               it comes near, and greets it, tipping its hat or waving; one
               standing alone lobs a snowball at a pointer that lingers. A
               fling of the page makes them all wobble. Under reduce motion
               they only stand.
            ---------------------------------------------------------- */
            schedule: function () {
                if (this.still) return;
                var self = this;
                this.timers.push(setTimeout(function () {
                    self.fightDue = true; stage.wake(); self.schedule();
                }, between(Math.random, 3500, 8000)));
            },
            life: function (t) {
                if (this.still || !this.snowmen) return stage.REST;
                var self = this, seen = this.snowmen.filter(function (m) { return !m.hidden; });
                /* The pointer. */
                seen.forEach(function (m) {
                    var cx = m.l + m.made.W / 2, cy = m.top + m.h * 0.35;
                    var near = Math.hypot(ptr.x - cx, ptr.y - cy) < 130;
                    if (near && !m.near) {
                        m.nearAt = t;
                        if (t - (m.greeted || -1e9) > 4) { m.greeted = t; self.greet(m, ptr.x > cx ? 1 : -1); }
                    }
                    m.near = near;
                    /* While it is near, the head follows the pointer and the
                       eyes look at it; away, both come back to rest. */
                    var dx = clamp((ptr.x - cx) / 120, -1, 1), dy = clamp((ptr.y - (m.top + m.made.pivots.eyes.y)) / 120, -1, 1);
                    var look = near ? Math.round(dx * 10) : 0;
                    /* The sleigh over their margin: they look up after it,
                       and wave with both arms as it comes. */
                    /* A firework over their margin: they look up at it, and
                       at midnight cheer with both arms. */
                    if (spectacle && spectacle.side === m.side && !(sleigh && sleigh.side === m.side)) {
                        look = Math.round(clamp((spectacle.x - cx) / 150, -1, 1) * 12);
                        if (spectacle.cheer && t - (m.cheered || -1e9) > 5) {
                            m.cheered = t;
                            play(m.part.armL, 'wave', 1700);
                            play(m.part.armR, 'wave', 1700);
                            play(m.body, 'hop', 900);
                        }
                    }
                    if (sleigh && sleigh.side === m.side) {
                        look = Math.round(clamp((sleigh.x - cx) / 150, -1, 1) * 12);
                        if (t - (m.cheered || -1e9) > 5) {
                            m.cheered = t;
                            play(m.part.armL, 'wave', 1700);
                            play(m.part.armR, 'wave', 1700);
                        }
                    }
                    var eyes = near ? (dx * 1.6).toFixed(1) + 'px ' + (dy * 1.1).toFixed(1) + 'px' : '0px 0px';
                    if (look !== m.looked) { m.part.headgroup.style.setProperty('--look', look + 'deg'); m.looked = look; }
                    if (eyes !== m.eyed) { m.part.eyes.style.setProperty('--gaze', eyes); m.eyed = eyes; }
                    /* Alone in its margin, it lobs one at a lingering pointer. */
                    var alone = !seen.some(function (o) { return o !== m && o.side === m.side; });
                    var inMargin = ptr.x < geo.bodyL - 8 || ptr.x > geo.bodyR + 8;
                    if (near && alone && inMargin && t - m.nearAt > 1.2 && t - m.lobbed > 3.5 &&
                        Math.hypot(ptr.x - cx, ptr.y - cy) > 50 && !stage.blocked(ptr.x, ptr.y)) {
                        m.lobbed = t;
                        self.toss(m, { x: ptr.x, y: ptr.y }, null, 0);
                    }
                });
                /* A fling of the page. */
                if (stage.flung > 0 && !this.flung) {
                    seen.forEach(function (m) {
                        play(m.body, 'wobble', 950);
                        if (m.part.hat) play(m.part.hat, 'flutter', 650);
                    });
                }
                this.flung = stage.flung > 0;
                /* A fight, when one is due and two share a margin. */
                if (this.fightDue) {
                    this.fightDue = false;
                    var pairs = [];
                    seen.forEach(function (a) { seen.forEach(function (b) { if (a !== b && a.side === b.side) pairs.push([a, b]); }); });
                    if (pairs.length && !document.hidden) {
                        var pr = pairs[(Math.random() * pairs.length) | 0];
                        this.toss(pr[0], null, pr[1], 0);
                    }
                }
                /* A pointer lingering by a lone snowman needs frames to be
                   counted in, a few a second; a flying snowball, every one. */
                this.balls = this.balls.filter(function (b) { return b.step(t); });
                if (this.balls.length) return stage.BUSY;
                return seen.some(function (m) { return m.near; }) ? stage.IDLE : stage.REST;
            },
            /* A greeting to the pointer, toward its side: a hat tipped (the
               arm reaching up to it, a nod, a little bow), a wave and a nod,
               or a hop for joy with both arms up. */
            greet: function (m, toward) {
                var arm = m.part[toward > 0 ? 'armR' : 'armL'], kind = Math.random();
                [m.body, m.part.headgroup, m.part.hat].forEach(function (el) {
                    if (el) el.style.setProperty('--toward', toward);
                });
                if (m.part.hat && kind < 0.55) {
                    play(arm, 'reach', 1400);
                    play(m.part.hat, 'tip', 1400);
                    play(m.part.headgroup, 'nod', 1400);
                    play(m.body, 'bow', 1400);
                } else if (kind < 0.8) {
                    play(arm, 'wave', 1700);
                    play(m.part.headgroup, 'nod', 1400);
                } else {
                    play(m.body, 'hop', 900);
                    play(m.part.armL, 'wave', 1700);
                    play(m.part.armR, 'wave', 1700);
                }
            },
            /* Wind up the arm toward the mark and throw; on a hit the mark
               wobbles, sometimes loses its hat for a moment, and likely
               throws back: a rally, each return a little less likely. */
            toss: function (from, at, mark, rally) {
                var self = this, cx = from.l + from.made.W / 2;
                var to = at || { x: mark.l + mark.made.chest.x, y: mark.top + mark.made.chest.y };
                var arm = to.x > cx ? 'R' : 'L';
                play(from.part['arm' + arm], 'throw', 600);
                from.body.style.setProperty('--toward', to.x > cx ? 1 : -1);
                play(from.body, 'heave', 700);
                /* The mark sometimes sees it coming and ducks aside. */
                var dodge = mark && Math.random() < 0.3;
                this.timers.push(setTimeout(function () {
                    if (from.hidden || (mark && mark.hidden)) return;
                    var hand = from.made.hands[arm];
                    var a = { x: from.l + hand.x, y: from.top + hand.y };
                    var b = mark ? { x: mark.l + mark.made.chest.x, y: mark.top + mark.made.chest.y } : to;
                    var away = mark && b.x > a.x ? 1 : -1;
                    if (dodge) b = { x: b.x + away * mark.made.W * 0.45, y: b.y + mark.h * 0.25 };
                    var dur = clamp(Math.hypot(b.x - a.x, b.y - a.y) / 520, 0.5, 1.1);
                    self.balls.push(snowball(self.layer, a, b, dur, self.thrown++));
                    stage.wake();
                    if (!mark) return;
                    if (dodge) {
                        mark.body.style.setProperty('--away', -away);   /* away from where it passes */
                        self.timers.push(setTimeout(function () { play(mark.body, 'dodge', 800); }, Math.max(0, dur * 1000 - 380)));
                    }
                    self.timers.push(setTimeout(function () {
                        if (!dodge) {
                            play(mark.body, 'wobble', 950);
                            if (mark.part.hat && Math.random() < 0.5) play(mark.part.hat, 'knock', 1150);
                            /* A hit: the thrower, now and then, both arms up. */
                            if (Math.random() < 0.4) { play(from.part.armL, 'wave', 1700); play(from.part.armR, 'wave', 1700); }
                        }
                        if (Math.random() < 0.85 - 0.15 * rally) {
                            self.timers.push(setTimeout(function () {
                                if (!mark.hidden && !from.hidden) self.toss(mark, null, from, rally + 1);
                            }, between(Math.random, 700, 1500)));
                        }
                    }, dur * 1000));
                }, 260));
            },
            unmount: function () {
                this.timers.forEach(clearTimeout);
                this.balls.forEach(function (b) { b.sprite.remove(); });
                this.el.remove();
            },

            footText: function () {
                var all = document.getElementsByTagName('footer'), f = all[all.length - 1];
                if (!f || f.getBoundingClientRect().top >= geo.vh) return Infinity;
                var low = -Infinity;
                f.querySelectorAll('a, span, p, small').forEach(function (el) {
                    var rc = el.getBoundingClientRect();
                    if (rc.height && rc.bottom > low) low = rc.bottom;
                });
                return low === -Infinity ? Infinity : low;
            }
        };
    }

    /* ------------------------------------------------------------------
       Christmas: Santa's sleigh on Christmas Eve and Christmas Day, and
       presents in the snow on Christmas morning. By the reader's own
       calendar, as the weather is.
    ------------------------------------------------------------------ */

    function christmasDay(now) { return now.getMonth() === 11 && now.getDate() === 25; }
    function sleighDays(now) { return now.getMonth() === 11 && (now.getDate() === 24 || now.getDate() === 25); }

    /* Where the sleigh is while it flies, for the snowmen to look up and
       wave: {x, y, side} (side 0 the left margin, 1 the right), or null. */
    var sleigh = null;

    /* Presents at a snowman's feet: two or three boxes, wrapped in the
       scarves' colors and gold, tied with a ribbon and a bow. */
    var WRAPS = [['#8e1f24', '#d9b45a'], ['#2f6a45', '#e8dcc0'], ['#c98532', '#8e1f24'], ['#5d7896', '#f2ead8']];

    function presentsCanvas(W, h, r, dpr) {
        var H = Math.round(h * 0.34), c = document.createElement('canvas');
        c.width = Math.round(W * dpr); c.height = Math.round(H * dpr);
        c.style.width = W + 'px'; c.style.height = H + 'px';
        var ctx = c.getContext('2d');
        ctx.scale(dpr, dpr);
        var n = 2 + (r() < 0.5 ? 1 : 0);
        var spots = [0.12, 0.8, 0.3].slice(0, n);
        spots.forEach(function (f, i) {
            var s = h * between(r, 0.13, 0.19), bw = s * between(r, 1.0, 1.35);
            var x = W * f - bw / 2, y = H - s - h * 0.02;
            var wrap = WRAPS[(r() * WRAPS.length) | 0];
            var g = ctx.createLinearGradient(x, y, x + bw, y + s);
            g.addColorStop(0, wrap[0]); g.addColorStop(1, 'rgba(10, 14, 20, 0.9)');
            ctx.fillStyle = wrap[0]; ctx.fillRect(x, y, bw, s);
            ctx.fillStyle = g; ctx.globalAlpha = 0.45; ctx.fillRect(x, y, bw, s); ctx.globalAlpha = 1;
            ctx.fillStyle = wrap[1];
            ctx.fillRect(x + bw * 0.44, y, bw * 0.12, s);
            ctx.fillRect(x, y + s * 0.42, bw, s * 0.14);
            /* the bow */
            ctx.beginPath();
            ctx.ellipse(x + bw * 0.42, y - s * 0.06, s * 0.13, s * 0.08, -0.5, 0, Math.PI * 2);
            ctx.ellipse(x + bw * 0.58, y - s * 0.06, s * 0.13, s * 0.08, 0.5, 0, Math.PI * 2);
            ctx.fill();
            /* snow on its lid */
            ctx.fillStyle = 'rgba(238, 243, 248, 0.9)';
            ctx.beginPath();
            ctx.moveTo(x - 0.5, y + 1);
            ctx.quadraticCurveTo(x + bw * 0.25, y - s * 0.07, x + bw * 0.4, y);
            ctx.lineTo(x + bw * 0.6, y);
            ctx.quadraticCurveTo(x + bw * 0.8, y - s * 0.06, x + bw + 0.5, y + 1);
            ctx.lineTo(x + bw + 0.5, y + s * 0.06); ctx.lineTo(x - 0.5, y + s * 0.06);
            ctx.closePath(); ctx.fill();
        });
        return c;
    }

    /* The team, facing right, its middle at (0, 0) and S long: the sleigh
       behind (Santa, his sack, a lantern at the front), the reins, four
       reindeer in file and Rudolph leading, their legs at a gallop by
       phase, his nose lit (flare, 0 to 1, when startled). Muted colors
       of the night, each shape rimmed faintly by the snow light. */
    function drawTeam(c, S, phase, t, flare) {
        var RIM = 'rgba(205, 218, 236, 0.45)';
        c.lineJoin = 'round'; c.lineCap = 'round';
        function rimmed(fill) {
            c.fillStyle = fill; c.fill();
            c.strokeStyle = RIM; c.lineWidth = Math.max(0.8, S * 0.004); c.stroke();
        }
        var by = S * 0.05;
        /* The deer, the leader last so he is in front. */
        var deer = [-0.07, 0.08, 0.23, 0.39];
        var heads = [];
        deer.forEach(function (fx, i) {
            var s = S * 0.13, cx = fx * S, cy = by - S * 0.05 + Math.sin(phase + i * 1.3) * S * 0.008;
            var ph = phase + i * 0.9;
            /* legs: front and back pairs, at a gallop */
            c.strokeStyle = '#3e3229'; c.lineWidth = Math.max(1, s * 0.07);
            [[0.3, 0], [0.22, 1.6], [-0.28, 3.1], [-0.36, 4.4]].forEach(function (lg, j) {
                var a = Math.PI / 2 + Math.sin(ph + lg[1]) * 0.6 * (j < 2 ? -1 : 1);
                var kx = cx + lg[0] * s + Math.cos(a) * s * 0.2, ky = cy + s * 0.12 + Math.sin(a) * s * 0.2;
                c.beginPath(); c.moveTo(cx + lg[0] * s, cy + s * 0.1); c.lineTo(kx, ky);
                c.lineTo(kx + Math.cos(a + (j < 2 ? 0.7 : -0.7)) * s * 0.18, ky + Math.sin(a + (j < 2 ? 0.7 : -0.7)) * s * 0.18);
                c.stroke();
            });
            /* body, neck and head */
            c.beginPath();
            c.ellipse(cx, cy, s * 0.5, s * 0.2, 0, 0, Math.PI * 2);
            rimmed('#5a4a3c');
            var hx = cx + s * 0.62, hy = cy - s * 0.34;
            c.beginPath();
            c.moveTo(cx + s * 0.3, cy - s * 0.12);
            c.quadraticCurveTo(cx + s * 0.5, cy - s * 0.2, hx - s * 0.05, hy + s * 0.05);
            c.lineTo(hx + s * 0.02, hy + s * 0.14);
            c.quadraticCurveTo(cx + s * 0.5, cy, cx + s * 0.38, cy + s * 0.08);
            c.closePath(); rimmed('#5a4a3c');
            c.beginPath();
            c.ellipse(hx + s * 0.06, hy + s * 0.02, s * 0.16, s * 0.08, 0.25, 0, Math.PI * 2);
            rimmed('#62513f');
            /* antlers */
            c.strokeStyle = '#8a7660'; c.lineWidth = Math.max(0.8, s * 0.035);
            [-1, 1].forEach(function (k) {
                var ax = hx - s * 0.04 + k * s * 0.03, ay = hy - s * 0.06;
                c.beginPath();
                c.moveTo(ax, ay); c.lineTo(ax - s * 0.12, ay - s * 0.22);
                c.moveTo(ax - s * 0.06, ay - s * 0.11); c.lineTo(ax + s * 0.02, ay - s * 0.2);
                c.moveTo(ax - s * 0.1, ay - s * 0.18); c.lineTo(ax - s * 0.2, ay - s * 0.24);
                c.stroke();
            });
            /* tail */
            c.beginPath(); c.ellipse(cx - s * 0.5, cy - s * 0.08, s * 0.06, s * 0.04, -0.5, 0, Math.PI * 2);
            c.fillStyle = '#c9bda9'; c.fill();
            heads.push({ x: hx + s * 0.2, y: hy + s * 0.04, chest: { x: cx + s * 0.4, y: cy - s * 0.05 } });
        });
        /* Rudolph's nose, glowing, flaring when startled. */
        var nose = heads[heads.length - 1], nr = S * 0.012 * (1 + 0.12 * Math.sin(t * 5)) * (1 + flare);
        var glow = c.createRadialGradient(nose.x, nose.y, 0, nose.x, nose.y, nr * 6);
        glow.addColorStop(0, 'rgba(255, 70, 55, 0.55)'); glow.addColorStop(1, 'rgba(255, 70, 55, 0)');
        c.fillStyle = glow; c.fillRect(nose.x - nr * 6, nose.y - nr * 6, nr * 12, nr * 12);
        c.fillStyle = '#ff5240';
        c.beginPath(); c.arc(nose.x, nose.y, nr, 0, Math.PI * 2); c.fill();
        /* The reins, from the sleigh to each chest. */
        var front = { x: -S * 0.2, y: by - S * 0.07 };
        c.strokeStyle = 'rgba(201, 161, 74, 0.55)'; c.lineWidth = Math.max(0.6, S * 0.0035);
        c.beginPath();
        heads.forEach(function (h) { c.moveTo(front.x, front.y); c.quadraticCurveTo((front.x + h.chest.x) / 2, front.y + S * 0.03, h.chest.x, h.chest.y); });
        c.stroke();
        /* The sleigh: its sack, Santa, the body, the runner, the lantern. */
        c.beginPath(); c.arc(-S * 0.45, by - S * 0.1, S * 0.05, 0, Math.PI * 2); rimmed('#5b4a36');
        var sx = -S * 0.36, sy = by - S * 0.12;
        c.beginPath(); c.arc(sx, sy, S * 0.05, 0, Math.PI * 2); rimmed('#8e2a2f');            /* Santa */
        c.beginPath(); c.ellipse(sx + S * 0.012, sy - S * 0.045, S * 0.022, S * 0.03, 0, 0, Math.PI * 2);
        c.fillStyle = '#e6ddd0'; c.fill();                                                  /* beard */
        c.beginPath(); c.arc(sx + S * 0.014, sy - S * 0.07, S * 0.019, 0, Math.PI * 2);
        c.fillStyle = '#d8b49c'; c.fill();                                                  /* face */
        c.beginPath();                                                                       /* hat */
        c.moveTo(sx - S * 0.006, sy - S * 0.08); c.lineTo(sx + S * 0.034, sy - S * 0.085);
        c.quadraticCurveTo(sx - S * 0.005, sy - S * 0.13, sx - S * 0.04, sy - S * 0.1);
        c.closePath(); c.fillStyle = '#8e2a2f'; c.fill();
        c.beginPath(); c.arc(sx - S * 0.042, sy - S * 0.098, S * 0.009, 0, Math.PI * 2);
        c.fillStyle = '#ece6da'; c.fill();
        c.beginPath();                                                                       /* body */
        c.moveTo(-S * 0.5, by - S * 0.11);
        c.quadraticCurveTo(-S * 0.51, by + S * 0.02, -S * 0.44, by + S * 0.03);
        c.lineTo(-S * 0.24, by + S * 0.03);
        c.quadraticCurveTo(-S * 0.2, by + S * 0.02, -S * 0.2, by - S * 0.07);
        c.quadraticCurveTo(-S * 0.27, by - S * 0.05, -S * 0.3, by - S * 0.08);
        c.lineTo(-S * 0.42, by - S * 0.08);
        c.quadraticCurveTo(-S * 0.46, by - S * 0.13, -S * 0.5, by - S * 0.11);
        c.closePath(); rimmed('#6b1d24');
        c.strokeStyle = '#c9a14a'; c.lineWidth = Math.max(0.8, S * 0.006);
        c.beginPath(); c.moveTo(-S * 0.47, by - S * 0.01); c.lineTo(-S * 0.23, by - S * 0.01); c.stroke();
        c.beginPath();                                                                       /* runner */
        c.moveTo(-S * 0.49, by + S * 0.07);
        c.lineTo(-S * 0.2, by + S * 0.07);
        c.quadraticCurveTo(-S * 0.15, by + S * 0.07, -S * 0.155, by + S * 0.03);
        c.quadraticCurveTo(-S * 0.16, by + S * 0.005, -S * 0.175, by + S * 0.02);
        c.stroke();
        c.beginPath(); c.moveTo(-S * 0.44, by + S * 0.03); c.lineTo(-S * 0.44, by + S * 0.07);
        c.moveTo(-S * 0.26, by + S * 0.03); c.lineTo(-S * 0.26, by + S * 0.07); c.stroke();
        var lamp = c.createRadialGradient(-S * 0.2, by - S * 0.08, 0, -S * 0.2, by - S * 0.08, S * 0.07);
        lamp.addColorStop(0, 'rgba(255, 214, 140, 0.9)'); lamp.addColorStop(0.25, 'rgba(255, 190, 100, 0.45)');
        lamp.addColorStop(1, 'rgba(255, 190, 100, 0)');
        c.fillStyle = lamp; c.fillRect(-S * 0.27, by - S * 0.15, S * 0.14, S * 0.14);
        return { x: -S * 0.35, y: by + S * 0.07 };                   /* where the wake leaves the runner */
    }

    function makeSanta(season) {
        return {
            season: season,
            mount: function (ctx) {
                this.layer = ctx.layer;
                this.still = ctx.still;
                this.on = sleighDays(new Date()) && !ctx.still;
                this.flight = null; this.timers = []; this.puffs = []; this.wake = null;
                this.eve = new Date().getDate() === 24;
                if (this.on) this.later(between(Math.random, 6000, 12000));
            },
            layout: function () {},
            later: function (ms) {
                var self = this;
                this.timers.push(setTimeout(function () { self.due = true; stage.wake(); }, ms));
            },
            next: function () {
                this.later(this.eve ? between(Math.random, 30000, 50000) : between(Math.random, 40000, 70000));
            },
            /* A loop in from a margin's outer edge and back out: a cubic
               whose controls stand far enough in that the loop's deepest
               point keeps the team just clear of the text, and whose top
               keeps clear of a header across the window. Each side and
               depth is tried in turn, and the first whose whole course
               is free of what is in that margin is flown. */
            plan: function () {
                var tries = [], self = this;
                [[1, geo.vw - geo.bodyR], [0, geo.bodyL]].forEach(function (m) {
                    if (m[1] >= 180) tries.push(m);
                });
                if (Math.random() < 0.5) tries.reverse();
                for (var i = 0; i < tries.length; i++) {
                    var side = tries[i][0], room = tries[i][1];
                    var S = clamp(room * 0.72, 130, 300);
                    var inner = side ? geo.bodyR + 24 + S * 0.55 : geo.bodyL - 24 - S * 0.55;
                    var outer = side ? geo.vw + S * 0.75 : -S * 0.75;
                    if (side ? inner > geo.vw - S * 0.3 : inner < S * 0.3) continue;
                    var cx = (inner - 0.25 * outer) / 0.75;
                    for (var depth = 0.34; depth >= 0.18; depth -= 0.08) {
                        var y0 = geo.top + S * 0.35 + between(Math.random, 0.06, 0.22) * geo.vh;
                        var y3 = y0 + between(Math.random, -0.06, 0.1) * geo.vh;
                        var D = depth * geo.vh;
                        var path = [[outer, y0], [cx, y0 + D], [cx, y3 + D], [outer, y3]];
                        if (Math.max(y0, y3) + D * 0.75 + S * 0.25 > geo.vh - 20) continue;
                        if (self.clear(path, S)) return { path: path, S: S, side: side };
                    }
                }
                return null;
            },
            point: function (P, u) {
                var v = 1 - u;
                return [v * v * v * P[0][0] + 3 * v * v * u * P[1][0] + 3 * v * u * u * P[2][0] + u * u * u * P[3][0],
                        v * v * v * P[0][1] + 3 * v * v * u * P[1][1] + 3 * v * u * u * P[2][1] + u * u * u * P[3][1]];
            },
            clear: function (P, S) {
                for (var k = 0; k <= 24; k++) {
                    var p = this.point(P, k / 24);
                    if (p[0] < -S || p[0] > geo.vw + S) continue;
                    if (stage.rectBlocked(p[0] - S * 0.5, p[1] - S * 0.2, p[0] + S * 0.5, p[1] + S * 0.12)) return false;
                }
                return true;
            },
            start: function (t) {
                var f = this.plan();
                if (!f) { this.next(); return; }
                var len = 0, prev = this.point(f.path, 0);
                for (var k = 1; k <= 30; k++) { var p = this.point(f.path, k / 30); len += Math.hypot(p[0] - prev[0], p[1] - prev[1]); prev = p; }
                f.dur = clamp(len / 240, 5, 10); f.u = 0; f.t0 = t; f.phase = 0; f.flare = 0; f.speed = 1;
                f.team = stage.sprite(this.layer);
                f.box = f.S * 1.3;
                if (this.wake) this.wake.remove();
                this.wake = stage.sprite(this.layer);
                this.wakeBox = f.side ? [geo.bodyR + 8, 0, geo.vw - geo.bodyR - 8, geo.vh] : [0, 0, geo.bodyL - 8, geo.vh];
                this.flight = f;
            },
            frame: function (dt, t) {
                if (!this.on) return stage.REST;
                if (this.due && !this.flight) {
                    this.due = false;
                    if (geo.margins && !document.hidden) this.start(t); else this.next();
                }
                var f = this.flight;
                if (f) {
                    /* Startled by the pointer: the nose flares and the team hurries. */
                    var here = this.point(f.path, Math.min(1, f.u));
                    if (Math.hypot(ptr.x - here[0], ptr.y - here[1]) < f.S * 0.6) { f.flare = 1; f.speed = 1.8; }
                    f.flare = Math.max(0, f.flare - dt * 0.8);
                    f.u += dt * f.speed / f.dur;
                    f.phase += dt * 14;
                    var p = this.point(f.path, Math.min(1, f.u)), q = this.point(f.path, Math.min(1, f.u + 0.01));
                    var dx = q[0] - p[0], dy = q[1] - p[1], left = dx < 0;
                    var tilt = clamp(Math.atan2(dy, Math.abs(dx) || 0.001), -0.45, 0.45);
                    var th = left ? -tilt : tilt, S = f.S, B = f.box, ph = f.phase, fl = f.flare;
                    f.team.draw(p[0] - B / 2, p[1] - B / 2, B, B, function (c) {
                        c.translate(p[0], p[1]);
                        c.rotate(th);
                        if (left) c.scale(-1, 1);
                        drawTeam(c, S, ph, t, fl);
                    });
                    /* The wake leaves the runner's middle: (-0.35 S, 0.12 S)
                       in the team's frame, turned and flipped as it is. */
                    var wx = (left ? 0.35 : -0.35) * S, wy = 0.12 * S;
                    this.puffs.push({ x: p[0] + wx * Math.cos(th) - wy * Math.sin(th),
                                      y: p[1] + wx * Math.sin(th) + wy * Math.cos(th), age: 0,
                                      r: between(Math.random, 1.2, 2.6), vx: between(Math.random, -8, 8) });
                    sleigh = { x: p[0], y: p[1], side: f.side };
                    if (f.u >= 1) { f.team.remove(); this.flight = null; sleigh = null; this.next(); }
                }
                /* The wake: puffs of snow drifting down and fading, in a
                   sprite over the margin flown, kept until the last fades. */
                this.puffs = this.puffs.filter(function (pf) { pf.age += dt; pf.y += 10 * dt; pf.x += pf.vx * dt; return pf.age < 1.6; });
                if (this.wake) {
                    var puffs = this.puffs, box = this.wakeBox;
                    this.wake.draw(box[0], box[1], box[2], box[3], function (c) {
                        puffs.forEach(function (pf) {
                            c.fillStyle = 'rgba(236, 243, 250, ' + (0.5 * (1 - pf.age / 1.6)).toFixed(3) + ')';
                            c.beginPath(); c.arc(pf.x, pf.y, pf.r, 0, Math.PI * 2); c.fill();
                        });
                    });
                    if (!this.flight && !puffs.length) { this.wake.remove(); this.wake = null; }
                }
                return this.flight || this.wake ? stage.BUSY : stage.REST;
            },
            unmount: function () {
                this.timers.forEach(clearTimeout);
                if (this.flight) this.flight.team.remove();
                if (this.wake) this.wake.remove();
                sleigh = null;
            }
        };
    }

    /* ------------------------------------------------------------------
       New Year's Eve: fireworks low over the drift, in the margins, from
       five in the evening of the 31st to two in the morning, by the
       reader's own clock; every few seconds through the evening, now and
       then two together, and a flurry in the minute either side of
       midnight. A rocket rises from the snow
       with a faint trail and bursts into sparks in the season's own
       colors (candle gold, holly, ice, fir), which fall and fade. Each
       firework is its own sprite (stage.js), cleared whole each time.
    ------------------------------------------------------------------ */

    function newYearsEve(now) {
        var m = now.getMonth(), d = now.getDate(), h = now.getHours();
        return (m === 11 && d === 31 && h >= 17) || (m === 0 && d === 1 && h < 2);
    }
    /* Seconds from midnight, by the clock (negative before it). */
    function toMidnight(now) {
        var mid = new Date(now.getFullYear() + (now.getMonth() === 11 ? 1 : 0), 0, 1);
        return (now - mid) / 1000;
    }

    var SPARKS = [['255, 206, 128', '255, 236, 190'], ['226, 92, 84', '255, 170, 150'],
                  ['150, 196, 236', '228, 242, 255'], ['110, 186, 132', '200, 238, 206']];

    /* Where a burst is, for the snowmen to look up at: {x, y, side, t}. */
    var spectacle = null;

    function makeFireworks(season) {
        return {
            season: season,
            mount: function (ctx) {
                this.layer = ctx.layer;
                this.on = newYearsEve(new Date()) && !ctx.still;
                this.shows = []; this.timers = []; this.cheer = false; this.cheered = false;
                if (this.on) this.later(between(Math.random, 1500, 4000));
            },
            layout: function () {},
            later: function (ms) {
                var self = this;
                this.timers.push(setTimeout(function () { self.due = true; stage.wake(); }, ms));
            },
            /* The next launch: every five to eleven seconds through the
               evening; in the minute either side of midnight, a flurry. */
            next: function () {
                var s = toMidnight(new Date()), finale = Math.abs(s) < 60;
                if (s >= 0 && s < 60 && !this.cheered) { this.cheered = true; this.cheer = true; }
                this.finale = finale;
                this.later(finale ? between(Math.random, 220, 650) : between(Math.random, 2500, 6000));
            },
            /* A spot in a margin with room for the burst, below the
               window's middle, clear of the text and of what stands there. */
            place: function () {
                var tries = [];
                [[0, 12, geo.bodyL - 20], [1, geo.bodyR + 20, geo.vw - 12]].forEach(function (m) {
                    if (m[2] - m[1] >= 120) tries.push(m);
                });
                for (var i = 0; i < 6 && tries.length; i++) {
                    var m = tries[(Math.random() * tries.length) | 0];
                    var R = clamp((m[2] - m[1]) * 0.3, 44, 135);
                    if (m[2] - m[1] < 2 * R + 8) continue;
                    var x = between(Math.random, m[1] + R, m[2] - R);
                    var y = between(Math.random, Math.max(geo.top + R * 1.2, geo.vh * 0.24), geo.vh * 0.6);
                    if (stage.rectBlocked(x - R, y - R, x + R, y + R * 1.5) ||
                        stage.rectBlocked(x - 6, y + R, x + 6, geo.vh - 30)) continue;
                    return { x: x, y: y, R: R, side: m[0] };
                }
                return null;
            },
            launch: function (t) {
                var at = this.place();
                if (!at) return;
                var col = SPARKS[(Math.random() * SPARKS.length) | 0];
                var col2 = Math.random() < 0.35 ? SPARKS[(Math.random() * SPARKS.length) | 0] : col;
                var n = 80 + ((Math.random() * 40) | 0), sparks = [];
                for (var i = 0; i < n; i++) {
                    /* Thrown so that the air (drag below, which stops a spark at
                       1/2.2 of its speed) leaves it near R out: a full flower,
                       its sparks at many depths, not a ring. */
                    var a = (i + Math.random() * 0.5) / n * Math.PI * 2, sp = at.R * 2.2 * between(Math.random, 0.45, 1.05);
                    sparks.push({ vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, c: i % 2 ? col : col2,
                                  tw: Math.random() * 6.28, life: between(Math.random, 1.6, 2.5) });
                }
                var x0 = at.x + between(Math.random, -at.R * 0.15, at.R * 0.15);
                this.shows.push({ at: at, x0: x0, y0: geo.vh - 24, rise: between(Math.random, 0.9, 1.3),
                                  t0: t, sparks: sparks, sprite: stage.sprite(this.layer) });
            },
            frame: function (dt, t) {
                if (!this.on) return stage.REST;
                if (this.due) {
                    this.due = false;
                    if (geo.margins && !document.hidden) {
                        this.launch(t);
                        /* Now and then two together; at midnight, often. */
                        if (Math.random() < (this.finale ? 0.5 : 0.25)) this.launch(t);
                    }
                    this.next();
                }
                var self = this;
                this.shows = this.shows.filter(function (f) {
                    var u = t - f.t0, at = f.at, R = at.R;
                    if (u > f.rise + 2.6) { f.sprite.remove(); return false; }
                    var l = Math.min(at.x - R * 1.4, f.x0 - 8), r = Math.max(at.x + R * 1.4, f.x0 + 8);
                    var top = at.y - R * 1.4, bottom = geo.vh;
                    f.sprite.draw(l, top, r - l, bottom - top, function (c) {
                        c.globalCompositeOperation = 'lighter';
                        if (u < f.rise) {
                            /* The rocket, easing as it climbs, and its trail. */
                            var k = u / f.rise, e = 1 - (1 - k) * (1 - k);
                            var rx = f.x0 + (at.x - f.x0) * e, ry = f.y0 + (at.y - f.y0) * e;
                            for (var j = 1; j <= 10; j++) {
                                var kk = Math.max(0, e - j * 0.025);
                                c.fillStyle = 'rgba(255, 214, 150, ' + (0.32 * (1 - j / 10)).toFixed(3) + ')';
                                c.beginPath();
                                c.arc(f.x0 + (at.x - f.x0) * kk, f.y0 + (at.y - f.y0) * kk, 1.1, 0, Math.PI * 2);
                                c.fill();
                            }
                            c.fillStyle = 'rgba(255, 236, 200, 0.95)';
                            c.beginPath(); c.arc(rx, ry, 1.7, 0, Math.PI * 2); c.fill();
                            return;
                        }
                        /* The burst: sparks thrown out, slowed by the air,
                           drawn down, each fading and twinkling as it goes. */
                        var s = u - f.rise;
                        if (s < 0.9) {
                            /* The flash, and a glow of the burst's color lighting
                               the air about it, fading as the sparks spread. */
                            var k0 = 1 - s / 0.9, gr = R * (0.6 + 0.8 * (1 - k0));
                            var glow = c.createRadialGradient(at.x, at.y, 0, at.x, at.y, gr);
                            glow.addColorStop(0, 'rgba(' + f.sparks[0].c[1] + ', ' + (0.55 * k0 * k0).toFixed(3) + ')');
                            glow.addColorStop(0.4, 'rgba(' + f.sparks[0].c[0] + ', ' + (0.16 * k0).toFixed(3) + ')');
                            glow.addColorStop(1, 'rgba(' + f.sparks[0].c[0] + ', 0)');
                            c.fillStyle = glow; c.fillRect(at.x - gr, at.y - gr, 2 * gr, 2 * gr);
                        }
                        var drag = (1 - Math.exp(-2.2 * s)) / 2.2;
                        f.sparks.forEach(function (p) {
                            if (s > p.life) return;
                            var fade = 1 - s / p.life, a = fade * (0.55 + 0.45 * Math.sin(p.tw + s * 18));
                            var x = at.x + p.vx * drag, y = at.y + p.vy * drag + 22 * s * s;
                            c.fillStyle = 'rgba(' + (s < 0.6 ? p.c[1] : p.c[0]) + ', ' + Math.max(0, Math.min(1, a * 1.15)).toFixed(3) + ')';
                            c.beginPath(); c.arc(x, y, 1.5 + fade * 1.3, 0, Math.PI * 2); c.fill();
                            /* a short tail, back along its way */
                            var bx = at.x + p.vx * drag * 0.8, by = at.y + p.vy * drag * 0.8 + 22 * s * s * 0.7;
                            c.strokeStyle = 'rgba(' + p.c[0] + ', ' + Math.max(0, a * 0.55).toFixed(3) + ')';
                            c.lineWidth = 1.3;
                            c.beginPath(); c.moveTo(bx, by); c.lineTo(x, y); c.stroke();
                        });
                        if (s < 1.2) {
                            /* The first burst after midnight is the one they
                               cheer, and it carries the cheer for as long as
                               it bursts. The flag was cleared in the frame
                               that set it, its rocket still climbing, and no
                               snowman cheered (audit 2026-12-08, J06). A
                               burst beside it that is not cheered does not
                               take the snowmen's eyes from it. */
                            if (self.cheer) { f.cheer = true; self.cheer = false; }
                            if (f.cheer || !(spectacle && spectacle.cheer && spectacle.t === t)) {
                                spectacle = { x: at.x, y: at.y, side: at.side, t: t, cheer: !!f.cheer };
                            }
                        }
                    });
                    return true;
                });
                if (spectacle && t - spectacle.t > 1.5) spectacle = null;
                return this.shows.length ? stage.BUSY : stage.REST;
            },
            unmount: function () {
                this.timers.forEach(clearTimeout);
                this.shows.forEach(function (f) { f.sprite.remove(); });
                spectacle = null;
            }
        };
    }

    /* ------------------------------------------------------------------
       Candlelight on the text (winter.css): which passage is at the
       reader's line, the band a little above the window's middle. An
       observer, not the scroll, finds it.
    ------------------------------------------------------------------ */

    function makeCandle(season) {
        return {
            season: season,
            mount: function () {
                var self = this;
                this.lit = null;
                var text = document.querySelectorAll('#markdownBody :is(p, li, dd, blockquote)');
                if (!text.length || !window.IntersectionObserver) return;
                this.seen = new Set();
                this.io = new IntersectionObserver(function (entries) {
                    entries.forEach(function (e) { if (e.isIntersecting) self.seen.add(e.target); else self.seen.delete(e.target); });
                    /* The first passage in the band, the innermost if one
                       holds another (a list item and its paragraph). With
                       none there (a heading, a figure), the last stays lit. */
                    var pick = null;
                    self.seen.forEach(function (el) {
                        if (!pick) { pick = el; return; }
                        var pos = pick.compareDocumentPosition(el);
                        if (pos & Node.DOCUMENT_POSITION_CONTAINED_BY) pick = el;
                        else if (!(pos & Node.DOCUMENT_POSITION_CONTAINS) && (pos & Node.DOCUMENT_POSITION_PRECEDING)) pick = el;
                    });
                    if (!pick || pick === self.lit) return;
                    if (self.lit) self.lit.classList.remove('winter-lit');
                    if (pick) pick.classList.add('winter-lit');
                    self.lit = pick;
                }, { rootMargin: '-38% 0px -52% 0px' });
                text.forEach(function (el) { self.io.observe(el); });
            },
            frame: function () { return stage.REST; },
            unmount: function () {
                if (this.io) this.io.disconnect();
                if (this.lit) this.lit.classList.remove('winter-lit');
            }
        };
    }

    /* For each season, in this order: the falling snow, the crystals in
       front of it, the lying snow in front of both. */
    Object.keys(LOOKS).forEach(function (season) {
        stage.register(makeSnow(season));
        stage.register(makeCrystals(season));
        stage.register(makeDrift(season));
        stage.register(makeCandle(season));
        stage.register(makeSanta(season));
        stage.register(makeFireworks(season));
    });
})();
