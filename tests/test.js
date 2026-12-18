// Run: deno run -A tests/test.js   (from the repository folder; no network, no install)
const root = new URL('..', import.meta.url);
const html = await Deno.readTextFile(new URL('index.html', root));
const logic = html.match(/<script id="logic">([\s\S]*?)<\/script>/)[1];
const CB = new Function('module', logic + '\nreturn CB;')(undefined);
let fails = 0, n = 0;
const ok = (c, m) => { n++; if (!c) { fails++; console.log('FAIL', m); } };
const eq = (a, b, m) => ok(JSON.stringify(a) === JSON.stringify(b), m);

// 1. round trip of every lineup on disk
const lineups = [];
for await (const e of Deno.readDir(new URL('tests/fixtures/', root))) if (/^lineup-.*\.json$/.test(e.name)) lineups.push('tests/fixtures/' + e.name);
for (const f of lineups) {
  let txt; try { txt = await Deno.readTextFile(new URL(f, root)); } catch { continue; }
  const cfg = CB.parseConfig(txt);
  eq(JSON.parse(CB.exportConfig(cfg)), JSON.parse(txt), 'round trip ' + f);
  // 2. editing one channel changes only that channel
  const before = JSON.parse(txt), c1 = CB.parseConfig(txt);
  c1.channels[c1.channels.length - 1].name = 'Renamed';
  c1.channels[c1.channels.length - 1].sources.push(CB.newSource('alltv'));
  const after = JSON.parse(CB.exportConfig(c1));
  eq(after.channels.slice(0, -1), before.channels.slice(0, -1), 'other channels untouched ' + f);
  eq(Object.keys(after).sort(), Object.keys(before).sort(), 'top-level keys kept ' + f);
  console.log('ok', f, cfg.channels.length, 'channels');
}
ok(lineups.length >= 2, 'found lineups');

// 3. ids
const cfg = CB.parseConfig(await Deno.readTextFile(new URL('tests/fixtures/lineup-26.json', root)));
const orig = cfg.channels[1], idsBefore = JSON.stringify([orig.id, orig.slots.map(s => s.id)]);
const nc = CB.newChannel(cfg, 'movies', 'X'); ok(/^[0-9a-f]{8}$/.test(nc.id), 'new channel id 8 hex');
const sl = CB.newSlot(cfg); ok(/^[0-9a-f]{6}$/.test(sl.id), 'new slot id 6 hex');
const withSlots = cfg.channels.find(c => c.slots.length);
const dup = CB.duplicateChannel(cfg, withSlots);
ok(dup.id !== withSlots.id && dup.slots.every((s, i) => s.id !== withSlots.slots[i].id && /^[0-9a-f]{6}$/.test(s.id)), 'duplicate gets new ids');
ok(!cfg.channels.some(c => c.number === dup.number), 'duplicate number is free');
eq(withSlots.slots.map(s => s.id), JSON.parse(JSON.stringify(withSlots.slots.map(s => s.id))), 'original slots untouched');
ok(idsBefore === JSON.stringify([orig.id, orig.slots.map(s => s.id)]), 'existing ids unchanged');
eq(Object.keys(nc).filter(k => k.startsWith('_') || ['home_guard', 'callsign', 'logo'].includes(k)), [], 'no internal/callsign/logo fields on new channel');
for (const t of CB.TYPES) ok(CB.newChannel(cfg, t).type === t, 'new ' + t);

// 4. library: XML and JSON give the same index
const lib = CB.parseLibraryXml(await Deno.readTextFile(new URL('tests/sample-videodb.xml', root)));
ok(lib.shows.length === 3 && lib.movies.length === 2, 'xml counts');
ok(lib.shows.find(s => s.title === 'Tom & Jerry'), 'entities decoded');
ok(lib.shows.find(s => s.title === 'Mr. Bean').year === 1990, 'year from premiered');
ok(lib.movies[0].set === 'Giants', 'movie set');
const lib2 = CB.parseLibrary(JSON.stringify(lib)); eq(lib2, lib, 'json library same shape');
const ix = CB.buildIndex(lib);
eq(ix.tvGenres, ['Animation', 'Comedy', 'Family'], 'tv genres');
eq(ix.networks, ['ITV', 'MGM', 'NBC'], 'networks');
const mc = s => CB.matchSource(s, ix);
eq(mc({ type: 'tvgenre', value: 'comedy' }), { shows: 2, movies: 0 }, 'tvgenre count');
eq(mc({ type: 'tvdecade', value: 1980 }), { shows: 1, movies: 0 }, 'decade');
eq(mc({ type: 'movies', genre: 'Animation', years: [1990, 1999] }), { shows: 0, movies: 1 }, 'movies filter');
eq(mc({ type: 'tag', value: ['classic'], what: 'both' }), { shows: 1, movies: 1 }, 'tag both');
eq(mc({ type: 'network', value: ['NBC'] }), { shows: 1, movies: 0 }, 'network exact');
eq(mc({ type: 'network', value: ['NB'] }), { shows: 0, movies: 0 }, 'network is not "contains"');
eq(mc({ type: 'studio', value: 'Warner', what: 'movies' }), { shows: 0, movies: 1 }, 'studio contains');
eq(mc({ type: 'movie', value: ['The Iron Giant (1999)'] }), { shows: 0, movies: 1 }, 'movie by title (year)');
ok(mc({ type: 'folder', path: '/x' }) === null, 'folder not countable');

// 4b. a real Kodi 21.3 export (the rig's 15 shows, 8 movies) equals what Kodi itself reports over JSON-RPC
const real = CB.parseLibraryXml(await Deno.readTextFile(new URL('tests/rig-videodb.xml', root)));
const truth = CB.parseLibraryJson(await Deno.readTextFile(new URL('tests/rig-library-truth.json', root)));
const srt = a => JSON.stringify(a.slice().sort((x, y) => x.title.localeCompare(y.title)));
ok(real.shows.length === 15 && real.movies.length === 8, 'rig export counts');
ok(srt(real.shows) === srt(truth.shows) && srt(real.movies) === srt(truth.movies), 'real export equals Kodi JSON-RPC data');

// 5. warnings
const lv = (s) => CB.checkSource(s, ix).map(p => p.level).join();
eq(lv({ type: 'tvshow', value: ['Seinfeld', 'Seinfled'] }), 'e', 'misspelt show flagged');
eq(lv({ type: 'tvshow', value: 'seinfeld' }), '', 'string value, any case');
eq(lv({ type: 'tvgenre', value: 'Westerns' }), 'e', 'unknown genre');
eq(lv({ type: 'weirdnew', x: 1 }), 'i', 'unknown type is info only');
ok(CB.checkSource({ type: 'tvshow', value: ['Nope'] }, null).length === 0, 'no library: no library warnings');
const t = CB.parseConfig('{"channels":[]}'); const ch = CB.newChannel(t, 'network', 'T', 5);
ch.slots.push(Object.assign(CB.newSlot(t), { sources: [{ type: 'tvshow', value: 'Nonexistent' }] })); t.channels.push(ch);
ok(CB.checkChannel(t, ch, ix).some(p => p.level === 'e' && /pinned slot/.test(p.text)), 'pinned slot warned');
ch.slot = 0; ok(CB.checkChannel(t, ch, ix).some(p => />>>/.test(p.text)), 'back-to-back note');
const ov = CB.parseConfig('{"channels":[]}'), oc = CB.newChannel(ov, 'network', 'O', 5);
const mk = (st, m, d) => Object.assign(CB.newSlot(ov), { start: st, minutes: m, days: d });
oc.slots = [mk('20:00', 30, 'all'), mk('20:15', 30, [2]), mk('21:00', 30, 'all'), mk('23:45', 30, [6]), mk('00:00', 30, [0])];
const pairs = CB.slotOverlaps(oc).map(p => oc.slots.indexOf(p[0]) + '-' + oc.slots.indexOf(p[1]));
eq(pairs, ['0-1', '3-4'], 'slot overlaps (incl. Sunday night into Monday); back to back is not overlap');
ok(CB.checkChannel(ov, oc, null).some(p => p.level === 'w' && /overlap/.test(p.text)), 'overlap warning');
oc.slots = [mk('10:00', 30, 'weekends'), mk('10:15', 30, [6]), mk('10:15', 30, 'weekdays')];
eq(CB.slotOverlaps(oc).map(p => oc.slots.indexOf(p[0]) + '-' + oc.slots.indexOf(p[1])), ['0-1'], '"weekends" means Sat+Sun');
eq(CB.daysKind('weekends'), 'weekends', 'weekends is a known days value');
eq(CB.OFFAIR_STYLES.map(o => o[0]), ['standby', 'bars', 'bars_tone'], 'off-air styles match the add-on');
ok(CB.parseConfig('[{"id":"a","number":1}]').channels.length === 1, 'bare list accepted');
try { CB.parseConfig('{"x":1}'); ok(false, 'rejects non-config'); } catch { ok(true, ''); }
ok(!CB.exportConfig(cfg).includes('Seinfeld Library'), 'library never exported');

// 5b. settings.xml: the rig's own file survives parse -> export unchanged, edits keep the rest
const sx = await Deno.readTextFile(new URL('tests/rig-settings.xml', root));
const sm = CB.parseSettings(sx);
const norm = x => x.replace(/\r\n/g, '\n').trim();
ok(norm(CB.exportSettings(sm)) === norm(sx), 'settings round trip is byte-for-byte (apart from line ends)');
const nItems = sm.items.length;
CB.setSetting(sm, 'guide_music_path', '/storage/music/guide/', '');
CB.setSetting(sm, 'weather_music_path', '/storage/music/wx/', '');
CB.setSetting(sm, 'logo_bug', 'true', 'true');
const sm2 = CB.parseSettings(CB.exportSettings(sm));
ok(CB.getSetting(sm2, 'guide_music_path', '') === '/storage/music/guide/' && CB.getSetting(sm2, 'weather_music_path', '') === '/storage/music/wx/', 'music folders set');
ok(!sm2.items.find(i => i.id === 'guide_music_path').attrs.default, 'changed value loses the default mark');
ok(sm2.items.find(i => i.id === 'logo_bug').attrs.default === 'true' && CB.getSetting(sm2, 'logo_bug') === 'true', 'value back at default is marked default');
ok(sm2.items.length <= nItems + 2, 'no settings added or lost');
const others = (a, b) => JSON.stringify(a.items.filter(i => !['guide_music_path', 'weather_music_path', 'logo_bug'].includes(i.id))) === JSON.stringify(b.items.filter(i => !['guide_music_path', 'weather_music_path', 'logo_bug'].includes(i.id)));
ok(others(CB.parseSettings(sx), sm2), 'every other setting unchanged');
ok(CB.exportSettings(CB.parseSettings('<settings version="2"><setting id="a">x &amp; &lt;y&gt;</setting></settings>')).includes('x &amp; &lt;y&gt;'), 'XML escapes survive');
const spec = JSON.parse(html.match(/<script id="spec" type="application\/json">([\s\S]*?)<\/script>/)[1]);
const specIds = spec.cats.flatMap(c => c.rows.filter(r => r.id).map(r => r.id));
ok(specIds.includes('guide_music_path') && specIds.includes('weather_music_path') && specIds.includes('logo_folder'), 'spec has guide/weather music and logo folder');
try { CB.parseSettings('{}'); ok(false, 'rejects non-settings'); } catch { ok(true, ''); }

// 5c. server mode helpers
const sv = CB.modelFromValues({ guide_title: 'Old', logo_bug: 'false', hidden: 'x' });
const orig2 = { guide_title: 'Old', logo_bug: 'false', hidden: 'x' };
eq(CB.settingsChanges(sv, orig2, null), null, 'no change, nothing to send');
CB.setSetting(sv, 'guide_title', 'New', 'Old'); CB.setSetting(sv, 'hidden', 'y', 'x');
eq(CB.settingsChanges(sv, orig2, ['guide_title', 'logo_bug']), { guide_title: 'New' }, 'changed values only, only ids the page lists');
eq(CB.specIds(spec).includes('guide_music_path'), true, 'specIds');
eq(CB.explainReply(200, {}).kind, 'ok', 'reply ok'); eq(CB.explainReply(409, { changed: true, error: 'x' }).kind, 'conflict', 'reply conflict');
eq(CB.explainReply(401, { tries_left: 3 }).triesLeft, 3, 'reply pin'); eq(CB.explainReply(429, {}).kind, 'locked', 'reply locked');
eq(CB.explainReply(422, { error: 'no', errors: ['a', 'b'] }).errors, ['a', 'b'], 'reply invalid lists errors');
eq(CB.explainReply(500, {}).errors.length, 1, 'reply error has a message');

// 5d. CableBox 42 1.2.3 adds the banner choice Off: a 1.2.2 box is not offered it, an unknown box version is listed with a note
const banner = spec.cats.flatMap(c => c.rows).find(r => r.id === 'banner_secs');
eq(banner.o, ['Off', '3', '6', '10'], 'banner choices in the spec');
eq(banner.since, { Off: '1.2.3' }, 'Off is marked as needing 1.2.3');
eq(CB.choicesFor(banner, '6', '1.2.2').map(c => c.value), ['3', '6', '10'], 'a 1.2.2 box is not offered Off');
eq(CB.choicesFor(banner, '6', '1.2.3').map(c => c.value), ['Off', '3', '6', '10'], 'a 1.2.3 box is offered Off');
eq(CB.choicesFor(banner, '6', '1.3.0').map(c => c.value), ['Off', '3', '6', '10'], 'later boxes too');
eq(CB.choicesFor(banner, '6', '').find(c => c.value === 'Off').label, 'Off (needs CableBox 42 1.2.3)', 'standalone page: Off with a note');
eq(CB.choicesFor(banner, '6', null).find(c => c.value === 'Off').label, 'Off (needs CableBox 42 1.2.3)', 'unknown version: same note');
eq(CB.choicesFor(banner, 'Off', '1.2.2')[0], { value: 'Off', label: 'Off (not on this box: kept as it is)' }, 'Off on a 1.2.2 box is shown as it is');
eq(CB.choicesFor(banner, 'Weird', '1.2.3')[0], { value: 'Weird', label: 'Weird (not a known value: kept as it is)' }, 'unknown value shown as it is');
eq(CB.knownValue(banner, 'Weird'), false, 'unknown value is not a known value');
eq(CB.knownValue(banner, 'Off'), true, 'Off is a known value (it may be kept)');
eq(CB.versionAtLeast('1.2.2', '1.2.3'), false, '1.2.2 < 1.2.3');
eq(CB.versionAtLeast('1.2.3~build3', '1.2.3'), true, 'a 1.2.3 test build counts as 1.2.3');
eq(CB.versionAtLeast('1.10.0', '1.9.9'), true, 'numbers, not text');
eq(CB.versionAtLeast('', '1.2.3'), false, 'unknown box version is not at least anything');

// 5e. an unknown value survives: parse -> export, and an untouched one is never sent back
const unk = '<settings version="2">\n    <setting id="banner_secs">Weird</setting>\n    <setting id="logo_bug" default="true">true</setting>\n</settings>\n';
const mu = CB.parseSettings(unk);
eq(CB.getSetting(CB.parseSettings(CB.exportSettings(mu)), 'banner_secs'), 'Weird', 'unknown value survives export');
const origU = { banner_secs: 'Weird', logo_bug: 'true' };
eq(CB.settingsChanges(CB.modelFromValues(origU), origU, CB.specIds(spec)), null, 'an untouched unknown value is not sent');

// 5f. a settings.xml from CableBox 42 1.2.3 with banner Off: kept as it is
const off = sx.replace(/(<setting id="banner_secs"[^>]*>)[^<]*<\/setting>|<setting id="banner_secs"[^>]*\/>/, '<setting id="banner_secs">Off</setting>');
eq(/banner_secs">Off</.test(off), true, 'test file has banner Off');
eq(norm(CB.exportSettings(CB.parseSettings(off))), norm(off), 'a 1.2.3 settings.xml with Off round-trips unchanged');

// 5g. the rig's own settings.xml from CableBox 42 1.2.3 build 3: imports and exports unchanged, every value a known one,
// and setting banner Off changes that line only
const sx3 = await Deno.readTextFile(new URL('tests/rig-settings-1.2.3.xml', root));
const sm3 = CB.parseSettings(sx3);
ok(norm(CB.exportSettings(sm3)) === norm(sx3), 'rig 1.2.3 settings round trip is byte-for-byte (apart from line ends)');
ok(sm3.items.some(i => i.id === 'tool_never_air') && sm3.items.some(i => i.id === 'tool_menu'), 'the new tool rows in the file are kept');
const unknown3 = spec.cats.flatMap(c => c.rows).filter(r => r.id && !CB.knownValue(r, CB.getSetting(sm3, r.id, r.d))).map(r => r.id);
eq(unknown3, [], 'every value in the rig 1.2.3 file is one the page knows');
CB.setSetting(sm3, 'banner_secs', 'Off', banner.d);
const lines3 = s => norm(s).split('\n');
const a3 = lines3(sx3), b3 = lines3(CB.exportSettings(sm3));
eq(a3.length, b3.length, 'banner Off adds or drops no line');
eq(a3.filter((l, i) => l !== b3[i]).length, 1, 'banner Off changes one line');
ok(b3.includes('    <setting id="banner_secs">Off</setting>'), 'banner Off written as Kodi does (no default mark)');

// 6. page makes no network requests: no URLs to load, strict CSP
ok(!/(src|href)=["']https?:/i.test(html) && !/@import|XMLHttpRequest|WebSocket|sendBeacon|localStorage/.test(html), 'no other network or storage code');
const fetches = html.match(/fetch\([^)]{0,30}/g) || [];
ok(fetches.length === 3 && fetches.every(f => /^fetch\('\.\/api\//.test(f)), 'the only fetches are relative ./api/ calls: ' + fetches.join(' | '));
ok(/if\(\/\^https\?:\$\/\.test\(location\.protocol\)&&!\/\(\^\|\\\.\)github\\\.io\$\/i\.test\(location\.hostname\)\)\{[^\n]*\n\s*fetch\('\.\/api\/ping'/.test(html), 'nothing is requested unless the page came over http(s), and never on GitHub Pages');
ok(/img-src data: blob:/.test(html) && /default-src 'none'; connect-src 'self'/.test(html) && !/connect-src[^;"]*(https?:|\*)/.test(html), 'CSP: nothing but the server it came from');

// ---- guide views
{
  const G = { channels: [
    { id: 'a1', number: 3, name: 'A', type: 'network',
      dayparts: [{ label: 'Cartoons', start: '06:00', end: '12:00', days: 'weekends', sources: [{ type: 'tvgenre', value: ['Animation'] }] },
                 { label: 'Late', start: '22:00', end: '02:00', days: [0], sources: [{ type: 'tvshow', value: ['Cheers'] }] }],
      offair: [{ start: '02:00', end: '05:00', days: 'all' }],
      slots: [{ id: 's', label: 'Movie night', start: '23:30', minutes: 120, days: [4], sources: [] }] },
    { id: 'b2', number: 2, name: 'B', type: 'guide' }] };
  const sat = CB.ruleDay(G.channels[0], 5), mon = CB.ruleDay(G.channels[0], 0), tue = CB.ruleDay(G.channels[0], 1), sat2 = CB.ruleDay(G.channels[0], 5);
  eq(sat.filter(x => x.kind === 'block').map(x => [x.s, x.e, x.text]), [[360, 720, 'Cartoons']], 'weekend block shows on Saturday');
  eq(CB.ruleDay(G.channels[0], 2).filter(x => x.kind === 'block'), [], 'and not on Wednesday');
  eq(mon.filter(x => x.kind === 'block').map(x => [x.s, x.e]), [[1320, 1440]], 'a block that crosses midnight starts Monday at 22:00');
  eq(tue.filter(x => x.kind === 'block').map(x => [x.s, x.e]), [[0, 120]], 'and carries into Tuesday until 02:00');
  eq(CB.ruleDay(G.channels[0], 5).filter(x => x.kind === 'slot').map(x => [x.s, x.e, x.text]), [[0, 90, 'Movie night']], 'a late slot spills into the next day (Fri 23:30 + 120 min)');
  eq(CB.ruleDay(G.channels[0], 4).filter(x => x.kind === 'slot').map(x => [x.s, x.e]), [[1410, 1440]], 'and starts on Friday');
  eq(mon.filter(x => x.kind === 'off').map(x => [x.s, x.e]), [[120, 300]], 'off-air hours every day');
  eq(CB.ruleGrid(G, 0).map(r => r.number), [2, 3], 'rows sorted by channel number');
  eq(CB.ruleDay(G.channels[0], 5).map(x => x.ref.list + ':' + x.ref.i), ['slots:0', 'offair:0', 'dayparts:0'], 'each guide cell remembers which rule it came from (so a click can open it)');
  const sched = { enabled: true, now: 1000, utc_offset: -21600, channels: { a1: { until: 99999, blocks: [
    { s: 900, e: 2700, t: 'Cheers', k: 'show', sub: 'Pilot', lb: 'S01E01' }, { s: 2700, e: 4500, t: 'Taxi', k: 'show' }, { s: 99000, e: 99900, t: 'Far', k: 'show' }] } } };
  const bg = CB.boxGrid(sched, G, 1800, 1);
  eq(bg[1].items.map(i => [i.s, i.e, i.text]), [[0, 15, 'Cheers'], [15, 45, 'Taxi']], 'box grid clips blocks to the window, in minutes from its start');
  eq([bg[0].planned, bg[1].planned], [false, true], 'a channel with no schedule file is marked unplanned');
  eq(CB.clockText(0, -21600), '6:00pm', 'box clock = UTC + offset (UTC midnight is 6 pm at -6 h)');
  eq(CB.clockText(12 * 3600, 0), '12:00pm', 'noon');
  eq(CB.clockText(0, 0), '12:00am', 'midnight');
  eq(CB.hourLabels(1800, 1, 0).map(x => x.min), [0, 30], 'half-hour ticks');
  // a movie with an intro (CableBox 42 1.2.3): the block is the movie's from the slot's start; the intro is only an
  // entry inside it, which the box never sends to the page
  const si = { enabled: true, now: 1000, utc_offset: 0, channels: { a1: { until: 99999, blocks: [
    { s: 1800, e: 9000, t: 'Second Wind (1991)', k: 'show' }] } } };
  const ig = CB.boxGrid(si, G, 1800, 2);
  eq(ig[1].items.map(i => [i.s, i.text, i.startTs]), [[0, 'Second Wind (1991)', 1800]], 'intro slot: the movie at the slot time');
}

// 9. a channel's intro folder: set, kept on export and duplicate, blank removes the key; a special's is not here
{
  const c = CB.parseConfig(JSON.stringify({ version: 2, channels: [{ id: 'aaaaaaaa', number: 6, name: 'Films', type: 'movies', sources: [] }] }));
  const ch = c.channels[0];
  CB.setIntroPath(ch, '/storage/videos/Intros/');
  eq(JSON.parse(CB.exportConfig(c)).channels[0].intro_path, '/storage/videos/Intros/', 'intro folder saved as typed');
  eq(CB.duplicateChannel(c, ch).intro_path, '/storage/videos/Intros/', 'a duplicate keeps the intro folder');
  eq(CB.checkChannel(c, ch, null).filter(p => /intro/i.test(p.text)), [], 'no warning about the folder');
  CB.setIntroPath(ch, '   ');
  ok(!('intro_path' in ch), 'blank removes intro_path');
  CB.setIntroPath(ch, 'x'); CB.setIntroPath(ch, '');
  ok(!('intro_path' in JSON.parse(CB.exportConfig(c)).channels[0]), 'emptied: not in the file');
  const kept = { version: 2, channels: [{ id: 'aaaaaaaa', number: 6, name: 'Films', type: 'movies', sources: [], intro_path: 'smb://nas/intros/' }] };
  eq(JSON.parse(CB.exportConfig(CB.parseConfig(JSON.stringify(kept)))), kept, 'an intro folder from the box round-trips untouched');
}

console.log(n + ' checks, ' + fails + ' failed'); Deno.exit(fails ? 1 : 0);
