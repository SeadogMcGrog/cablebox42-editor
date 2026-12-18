"""Run: python tests/test_server.py   (plain Python, no Kodi). Starts the real server on localhost in a temp folder."""
import time, json, os, sys, urllib.parse, tempfile, time, unittest, urllib.request, urllib.error, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'addon', 'script.cablebox42.editor', 'resources', 'lib'))
import server as S

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 40
HTML = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
CH = {"version": 2, "channels": [{"id": "aaaaaaaa", "number": 3, "name": "A", "type": "network", "sources": [], "slots": [{"id": "s1s1s1"}]},
                                  {"id": "bbbbbbbb", "number": 4, "name": "B", "type": "movies", "sources": []}]}
SETTINGS_XML = '<settings version="2">\n    <setting id="guide_title">Old</setting>\n    <setting id="logo_bug">false</setting>\n    <setting id="hidden_thing">x</setting>\n</settings>\n'


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data, self.bk = os.path.join(self.tmp, 'data'), os.path.join(self.tmp, 'own', 'backups')
        os.makedirs(self.data)
        open(os.path.join(self.data, 'channels.json'), 'w').write(json.dumps(CH))
        open(os.path.join(self.data, 'settings.xml'), 'w').write(SETTINGS_XML)
        open(os.path.join(self.data, 'precious.txt'), 'w').write('keep')
        self.vals = {"guide_title": "Old", "logo_bug": "false"}
        self.sets = []
        self.box = "1.2.3"                                   # the installed CableBox 42 version (the hook's answer)
        hooks = {"library": lambda: S.library_from_rpc({"tvshows": [{"title": "Seinfeld", "year": 1989, "genre": ["Comedy"], "studio": ["NBC"], "tag": []}]},
                                                       {"movies": [{"title": "Heat", "year": 1995, "genre": ["Crime"], "studio": [], "tag": [], "set": ""}]}),
                 "get_settings": lambda ids: {i: self.vals.get(i, "") for i in ids},
                 "set_setting": lambda k, v: (self.sets.append((k, v)), self.vals.__setitem__(k, v)),
                 "box_version": lambda: self.box}
        self.logos = os.path.join(self.tmp, 'logos'); os.makedirs(self.logos)
        open(os.path.join(self.logos, 'Existing.png'), 'wb').write(PNG)
        open(os.path.join(self.logos, 'notes.txt'), 'w').write('not an image')
        hooks['logo_dir'] = lambda: self.logos
        self.ed = S.Editor(self.data, self.bk, HTML, '1234', hooks)
        self.port = self.ed.start(ports=range(18042, 18090), host='127.0.0.1')

    def tearDown(self):
        self.ed.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def post_logo(self, data, label, pin='1234'):
        req = urllib.request.Request('http://127.0.0.1:%d/api/logos' % self.port, method='POST', data=data)
        req.add_header('X-Editor-Pin', pin); req.add_header('X-Logo-Label', urllib.parse.quote(label))
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b'{}')

    def call(self, method, path, body=None, pin='1234'):
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path), method=method,
                                     data=json.dumps(body).encode() if body is not None else None)
        if pin:
            req.add_header('X-Editor-Pin', pin)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b'{}') if 'json' in r.headers.get('Content-Type', '') else r.read()
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b'{}')

    def channels_text(self):
        return open(os.path.join(self.data, 'channels.json'), encoding='utf-8').read()

    # ---- access
    def test_ping_needs_no_pin_page_loads_api_needs_pin(self):
        self.assertEqual(self.call('GET', '/api/ping', pin=None)[0], 200)
        self.assertEqual(self.call('GET', '/', pin=None)[0], 200)
        self.assertEqual(self.call('GET', '/api/file/channels.json', pin=None)[0], 401)
        self.assertEqual(self.call('GET', '/api/file/channels.json', pin='0000')[0], 401)
        self.assertEqual(self.call('GET', '/api/file/channels.json')[0], 200)

    def test_wrong_pins_are_limited(self):
        for _ in range(10):
            self.call('GET', '/api/library', pin=None)      # no PIN typed yet: not counted
        for _ in range(S.MAX_WRONG_PINS):
            self.call('GET', '/api/library', pin='9999')
        self.assertEqual(self.call('GET', '/api/library', pin='9999')[0], 429)
        self.assertEqual(self.call('GET', '/api/library')[0], 429, 'even the right PIN is refused once locked')

    def test_private_addresses_only(self):
        for ip in ('127.0.0.1', '192.168.1.20', '10.0.0.5', '172.16.4.4', '::1', 'fe80::1', '::ffff:192.168.0.9', 'fd00::5'):
            self.assertTrue(S.client_allowed(ip), ip)
        for ip in ('8.8.8.8', '172.32.0.1', '2001:4860::1', '::ffff:8.8.8.8', 'nonsense'):
            self.assertFalse(S.client_allowed(ip), ip)

    def test_only_named_paths(self):
        for p in ('/api/file/settings.xml', '/api/file/precious.txt', '/api/file/../precious.txt', '/etc/passwd', '/api/nope'):
            self.assertIn(self.call('GET', p)[0], (404, 400), p)
        self.assertEqual(self.call('PUT', '/api/file/precious.txt', {"text": "x"})[0], 404)
        self.assertEqual(self.call('POST', '/api/restore', {"name": "../data", "what": "channels"})[0], 400)
        self.assertEqual(open(os.path.join(self.data, 'precious.txt')).read(), 'keep')

    # ---- saving channels.json
    def test_save_replaces_in_one_step_and_backs_up(self):
        st, cur = self.call('GET', '/api/file/channels.json')
        new = json.loads(cur['text']); new['channels'][0]['name'] = 'Renamed'
        st, res = self.call('PUT', '/api/file/channels.json', {"text": json.dumps(new), "base": cur['hash']})
        self.assertEqual(st, 200, res)
        self.assertEqual(json.loads(self.channels_text())['channels'][0]['name'], 'Renamed')
        b = os.path.join(self.bk, res['backup'])
        self.assertEqual(json.load(open(os.path.join(b, 'channels.json'))), CH, 'backup holds the file as it was')
        self.assertTrue(os.path.exists(os.path.join(b, 'settings.xml')))
        self.assertEqual(sorted(os.listdir(self.data)), ['channels.json', 'precious.txt', 'settings.xml'], 'no temp file left')

    def test_clash_is_refused_then_force_works(self):
        st, cur = self.call('GET', '/api/file/channels.json')
        other = json.loads(self.channels_text()); other['channels'][1]['name'] = 'Edited on the TV'
        open(os.path.join(self.data, 'channels.json'), 'w').write(json.dumps(other))
        mine = json.loads(cur['text']); mine['channels'][0]['name'] = 'Mine'
        st, res = self.call('PUT', '/api/file/channels.json', {"text": json.dumps(mine), "base": cur['hash']})
        self.assertEqual(st, 409); self.assertTrue(res.get('changed'))
        self.assertEqual(json.loads(self.channels_text())['channels'][1]['name'], 'Edited on the TV', 'nothing overwritten')
        self.assertFalse(os.path.exists(self.bk) and os.listdir(self.bk), 'no backup for a refused save')
        st, res = self.call('PUT', '/api/file/channels.json', {"text": json.dumps(mine), "base": cur['hash'], "force": True})
        self.assertEqual(st, 200)
        saved = [d for d in os.listdir(self.bk)][0]
        self.assertEqual(json.load(open(os.path.join(self.bk, saved, 'channels.json')))['channels'][1]['name'], 'Edited on the TV')

    def test_bad_files_refused_nothing_written(self):
        before = self.channels_text()
        dup_num = json.loads(before); dup_num['channels'][1]['number'] = 3
        dup_id = json.loads(before); dup_id['channels'][1]['id'] = 'aaaaaaaa'
        no_id = json.loads(before); del no_id['channels'][0]['id']
        no_name = json.loads(before); no_name['channels'][0]['name'] = ''
        dup_slot = json.loads(before); dup_slot['channels'][0]['slots'].append({"id": "s1s1s1"})
        for bad in ('not json', '[]', '{"channels": 5}', json.dumps(dup_num), json.dumps(dup_id), json.dumps(no_id), json.dumps(no_name), json.dumps(dup_slot)):
            st, res = self.call('PUT', '/api/file/channels.json', {"text": bad})
            self.assertEqual(st, 422, bad[:40]); self.assertTrue(res['errors'])
        self.assertEqual(self.channels_text(), before)
        self.assertFalse(os.path.exists(self.bk) and os.listdir(self.bk))

    def test_backup_failure_refuses_the_save(self):
        os.makedirs(os.path.dirname(self.bk), exist_ok=True)
        open(self.bk, 'w').write('i am a file, not a folder')          # backups/ cannot be made
        before = self.channels_text()
        st, res = self.call('PUT', '/api/file/channels.json', {"text": before.replace('"A"', '"Z"')})
        self.assertEqual(st, 500); self.assertIn('backup', res['error'].lower())
        self.assertEqual(self.channels_text(), before)

    def test_only_20_backups_kept_and_only_ours_removed(self):
        os.makedirs(self.bk)
        os.makedirs(os.path.join(self.bk, 'not-a-backup'))
        open(os.path.join(self.bk, 'readme.txt'), 'w').write('mine')
        for i in range(25):
            os.makedirs(os.path.join(self.bk, '2020-01-%02d_000000' % (i + 1)))
        st, res = self.call('PUT', '/api/file/channels.json', {"text": self.channels_text()})
        self.assertEqual(st, 200)
        names = os.listdir(self.bk)
        dated = [n for n in names if S.BACKUP_RE.match(n)]
        self.assertEqual(len(dated), 20)
        self.assertIn('not-a-backup', names); self.assertIn('readme.txt', names)
        self.assertNotIn('2020-01-01_000000', names); self.assertIn(res['backup'], names)

    # ---- settings
    def test_settings_changed_values_only_through_the_hook(self):
        st, cur = self.call('GET', '/api/settings')
        self.assertEqual(cur['values']['guide_title'], 'Old')
        st, res = self.call('POST', '/api/settings', {"changes": {"guide_title": "New", "logo_bug": "true"}})
        self.assertEqual(st, 200, res)
        self.assertEqual(sorted(self.sets), [("guide_title", "New"), ("logo_bug", "true")], 'only the changed ids were written')
        self.assertTrue(os.path.exists(os.path.join(self.bk, res['backup'], 'settings.xml')))

    def test_bad_settings_refused(self):
        for ch in ({"hidden_thing": "x"}, {"tool_preview_promo": "x"}, {"logo_bug": "maybe"}, {"logo_corner": "9"}, {"guide_title": "a\nb"},
                   {"start_channel": "abc"}, {"horizon_hours": "7"}, {"guide_title": 5}, {}, "x"):
            st, res = self.call('POST', '/api/settings', {"changes": ch})
            self.assertEqual(st, 422, ch)
        self.assertEqual(self.sets, [])

    # ---- CableBox 42 version: the banner Off choice needs 1.2.3
    def test_off_accepted_on_1_2_3_refused_on_1_2_2(self):
        self.box = '1.2.2'
        st, res = self.call('POST', '/api/settings', {"changes": {"banner_secs": "Off"}})
        self.assertEqual(st, 422, res)
        self.assertEqual(len(res['errors']), 1)
        self.assertTrue(res['errors'][0].endswith(': needs CableBox 42 1.2.3 or later (this box has 1.2.2).'), res['errors'][0])
        self.assertEqual(self.sets, [], 'nothing written')
        self.box = '1.2.3~build3'
        st, res = self.call('POST', '/api/settings', {"changes": {"banner_secs": "Off"}})
        self.assertEqual(st, 200, res)
        self.assertEqual(self.vals['banner_secs'], 'Off')

    def test_version_unknown_refuses_off_but_not_other_choices(self):
        self.box = ''
        self.assertEqual(self.call('POST', '/api/settings', {"changes": {"banner_secs": "Off"}})[0], 422)
        self.assertEqual(self.call('POST', '/api/settings', {"changes": {"banner_secs": "7"}})[0], 422, 'not a choice at all')
        self.assertEqual(self.call('POST', '/api/settings', {"changes": {"guide_title": "New"}})[0], 200)

    def test_older_choices_fine_on_1_2_2(self):
        self.box = '1.2.2'
        st, res = self.call('POST', '/api/settings', {"changes": {"banner_secs": "10"}})
        self.assertEqual(st, 200, res)
        self.assertEqual(self.vals['banner_secs'], '10')

    def test_ping_says_which_version_the_box_has(self):
        self.box = '1.2.2'
        self.assertEqual(self.call('GET', '/api/ping', pin=None)[1]['box_version'], '1.2.2')

    def test_unknown_value_is_kept_unchanged(self):
        self.vals['banner_secs'] = 'Weird'
        st, cur = self.call('GET', '/api/settings')
        self.assertEqual(cur['values']['banner_secs'], 'Weird', 'shown as it is')
        st, res = self.call('POST', '/api/settings', {"changes": {"guide_title": "New"}})
        self.assertEqual(st, 200, res)
        self.assertEqual(self.sets, [('guide_title', 'New')], 'the unknown value is not written back')
        self.assertEqual(self.vals['banner_secs'], 'Weird')

    def test_rig_1_2_3_settings_all_accepted_on_1_2_3(self):
        vals = S.parse_settings_values(open(os.path.join(ROOT, 'tests', 'rig-settings-1.2.3.xml'), encoding='utf-8').read())
        for k, row in self.ed.spec.items():
            if k in vals:
                self.assertIsNone(S.check_setting(row, vals[k], '1.2.3'), k)
        self.assertIsNone(S.check_setting(self.ed.spec['banner_secs'], 'Off', '1.2.3'))

    def test_parse_version(self):
        self.assertEqual(S.parse_version('1.2.3~build3'), (1, 2, 3))
        self.assertEqual(S.parse_version('1.10.0'), (1, 10, 0))
        self.assertIsNone(S.parse_version(''))
        self.assertIsNone(S.parse_version(None))

    # ---- restore
    def test_restore_channels_and_settings(self):
        st, a = self.call('POST', '/api/settings', {"changes": {"guide_title": "New"}})
        b1 = a['backup']                                         # holds guide_title Old
        mine = json.loads(self.channels_text()); mine['channels'][0]['name'] = 'Changed'
        st, r = self.call('PUT', '/api/file/channels.json', {"text": json.dumps(mine)})
        self.assertEqual(self.call('GET', '/api/backups')[1]['backups'][0]['name'], r['backup'])
        st, res = self.call('POST', '/api/restore', {"name": r['backup'], "what": "channels"})
        self.assertEqual(st, 200, res)
        self.assertEqual(json.loads(self.channels_text()), CH, 'the file is back')
        self.assertNotEqual(res['backup'], r['backup'], 'a backup of the file it replaced was made')
        self.sets.clear()
        st, res = self.call('POST', '/api/restore', {"name": b1, "what": "settings"})
        self.assertEqual(st, 200, res)
        self.assertEqual(self.vals['guide_title'], 'Old')
        self.assertEqual(self.sets, [("guide_title", "Old")], 'no other setting was written')

    # ---- library
    def test_library_shape(self):
        st, lib = self.call('GET', '/api/library')
        self.assertEqual(lib, {"shows": [{"title": "Seinfeld", "year": 1989, "genre": ["Comedy"], "studio": ["NBC"], "tag": []}],
                               "movies": [{"title": "Heat", "year": 1995, "genre": ["Crime"], "studio": [], "tag": [], "set": ""}]})

    def test_stop_closes_the_port(self):
        self.ed.stop()
        with self.assertRaises(Exception):
            urllib.request.urlopen('http://127.0.0.1:%d/api/ping' % self.port, timeout=2)
        self.ed.start(ports=[self.port], host='127.0.0.1')        # and it can be started again on the same port

    def test_idle_clock_counts_api_use_not_ping(self):
        self.ed.last_activity = time.time() - 100
        self.call('GET', '/api/ping', pin=None)
        self.assertGreater(self.ed.idle_for(), 99)
        self.call('GET', '/api/library')
        self.assertLess(self.ed.idle_for(), 5)


    # ---- logos
    def test_logo_list_shows_images_only_and_serves_them(self):
        st, res = self.call('GET', '/api/logos')
        self.assertEqual([f['name'] for f in res['files']], ['Existing.png'])
        self.assertTrue(res['files'][0]['path'].endswith('Existing.png'))
        req = urllib.request.Request('http://127.0.0.1:%d/api/logo/Existing.png' % self.port, headers={'X-Editor-Pin': '1234'})
        with urllib.request.urlopen(req) as r:
            self.assertEqual(r.headers['Content-Type'], 'image/png'); self.assertEqual(r.read(), PNG)
        for bad in ('notes.txt', '..%2Fdata%2Fchannels.json', '../data/channels.json', 'missing.png', 'existing.PNG.x'):
            self.assertEqual(self.call('GET', '/api/logo/' + bad)[0], 404, bad)
        self.assertEqual(self.call('GET', '/api/logos', pin=None)[0], 401)

    def test_upload_new_logo_named_by_the_server(self):
        st, res = self.post_logo(PNG, 'Keystone')
        self.assertEqual(st, 200, res); self.assertEqual(res['name'], 'Keystone.png')
        self.assertEqual(open(os.path.join(self.logos, 'Keystone.png'), 'rb').read(), PNG)
        st, res = self.post_logo(b'\xff\xd8\xff\xe0' + b'0' * 30, 'Some Jpeg')
        self.assertEqual(res['name'], 'Some Jpeg.jpg', 'extension comes from the bytes')
        self.assertEqual(sorted(os.listdir(self.logos)), ['Existing.png', 'Keystone.png', 'Some Jpeg.jpg', 'notes.txt'], 'no temp file left')

    def test_upload_never_overwrites_and_never_leaves_the_folder(self):
        st, res = self.post_logo(PNG + b'new', 'Existing')
        self.assertEqual(st, 409); self.assertEqual(res['exists'], 'Existing.png')
        self.assertEqual(open(os.path.join(self.logos, 'Existing.png'), 'rb').read(), PNG, 'untouched')
        self.assertEqual(self.post_logo(PNG, 'existing')[0], 409, 'case-insensitive disks')
        st, res = self.post_logo(PNG, '../../data/channels')
        self.assertEqual(res['name'], 'datachannels.png')
        st, res = self.post_logo(PNG, '..\\..\\evil')
        self.assertEqual(res['name'], 'evil.png')
        st, res = self.post_logo(PNG, '///')
        self.assertEqual(res['name'], 'logo.png')
        self.assertEqual(json.load(open(os.path.join(self.data, 'channels.json'))), CH)
        self.assertEqual(sorted(os.listdir(self.data)), ['channels.json', 'precious.txt', 'settings.xml'])

    def test_upload_only_real_pictures_of_sane_size(self):
        self.assertEqual(self.post_logo(b'<svg xmlns="http://www.w3.org/2000/svg"/>', 'Vec')[0], 422)
        self.assertEqual(self.post_logo(b'MZ\x90\x00 not a picture', 'Prog')[0], 422)
        self.assertEqual(self.post_logo(b'', 'Empty')[0], 422)
        self.assertEqual(self.post_logo(PNG + b'0' * (S.MAX_LOGO + 1), 'Big')[0], 413)
        self.assertEqual(self.post_logo(PNG, 'Nope', pin='0000')[0], 401)
        self.assertEqual(sorted(os.listdir(self.logos)), ['Existing.png', 'notes.txt'])

    def test_no_logo_folder_means_logos_off(self):
        self.ed.hooks['logo_dir'] = lambda: ''
        self.assertEqual(self.call('GET', '/api/logos')[1]['enabled'], False)
        self.assertEqual(self.post_logo(PNG, 'X')[0], 409)

    def test_logo_note_passed_to_page(self):
        self.ed.hooks['logo_note'] = lambda: 'own folder'
        self.assertEqual(self.call('GET', '/api/logos')[1]['note'], 'own folder')
        self.ed.hooks['logo_dir'] = lambda: os.path.join(self.tmp, 'does-not-exist')
        self.assertEqual(self.call('GET', '/api/logos')[1]['enabled'], False)


    # ---- planned schedule (read only)
    def test_schedule_reads_only_files_named_after_channel_ids(self):
        sd = os.path.join(self.tmp, 'sched'); os.makedirs(sd)
        ids = [c['id'] for c in CH['channels']]
        now = time.time()
        json.dump({'until': now + 9, 'blocks': [{'s': now - 60, 'e': now + 1700, 't': 'Cheers', 'k': 'show', 'sub': 'Pilot', 'lb': 'S01E01'},
                                                   {'s': now + 400000, 'e': now + 401000, 't': 'Far future', 'k': 'show'}]},
                  open(os.path.join(sd, ids[0] + '.json'), 'w'))
        json.dump({'blocks': [{'s': now, 'e': now + 5, 't': 'Stray', 'k': 'show'}]}, open(os.path.join(sd, 'notachannel.json'), 'w'))
        self.ed.hooks['schedule_dir'] = lambda: sd
        st, res = self.call('GET', '/api/schedule')
        self.assertTrue(res['enabled']); self.assertEqual(list(res['channels']), [ids[0]])
        self.assertEqual([b['t'] for b in res['channels'][ids[0]]['blocks']], ['Cheers'], 'only the window around now')
        self.assertIn('utc_offset', res)
        self.assertEqual(self.call('GET', '/api/schedule', pin=None)[0], 401)
        self.assertEqual(self.call('POST', '/api/schedule', {})[0], 404)

    def test_schedule_with_intros_gives_the_movie_at_the_slot(self):
        # CableBox 42 1.2.3: the intro is a clip entry ("in": 1) at the slot's start; the block is the movie's
        sd = os.path.join(self.tmp, 'sched'); os.makedirs(sd)
        cid = CH['channels'][1]['id']; now = time.time(); s = now - 10
        json.dump({'until': now + 9000, 'blocks': [{'s': s, 'e': s + 7200, 't': 'Heat (1995)', 'k': 'show'}],
                   'entries': [{'s': s, 'e': s + 30, 'k': 'clip', 'p': '/intros/Feature Presentation.mp4', 't': 'Heat (1995)', 'in': 1},
                               {'s': s + 30, 'e': s + 7000, 'k': 'show', 'p': '/movies/Heat.mkv', 't': 'Heat (1995)'}]},
                  open(os.path.join(sd, cid + '.json'), 'w'))
        self.ed.hooks['schedule_dir'] = lambda: sd
        res = self.call('GET', '/api/schedule')[1]
        b = res['channels'][cid]['blocks']
        self.assertEqual([(x['s'], x['t']) for x in b], [(s, 'Heat (1995)')])
        self.assertNotIn('Feature Presentation', json.dumps(res), 'the intro is never shown')

    def test_save_never_touches_a_specials_intro_folder(self):
        # a special's own intro folder is in calendar.json, which the editor never reads or writes
        cal = os.path.join(self.data, 'calendar.json')
        cal_text = json.dumps({"specials": [{"id": "xmas", "blocks": [{"channel": "bbbbbbbb", "intro_path": "/storage/Christmas intros/"}]}]})
        open(cal, 'w').write(cal_text)
        before = os.stat(cal).st_mtime_ns
        st, cur = self.call('GET', '/api/file/channels.json')
        new = json.loads(cur['text']); new['channels'][1]['intro_path'] = '/storage/Intros/'
        st, res = self.call('PUT', '/api/file/channels.json', {"text": json.dumps(new), "base": cur['hash']})
        self.assertEqual(st, 200, res)
        self.assertEqual(json.loads(self.channels_text())['channels'][1]['intro_path'], '/storage/Intros/')
        st, cur = self.call('GET', '/api/file/channels.json')
        new = json.loads(cur['text']); del new['channels'][1]['intro_path']
        self.assertEqual(self.call('PUT', '/api/file/channels.json', {"text": json.dumps(new), "base": cur['hash']})[0], 200)
        self.assertNotIn('intro_path', json.loads(self.channels_text())['channels'][1])
        st, r = self.call('POST', '/api/restore', {"name": res['backup'], "what": "channels"}); self.assertEqual(st, 200, r)
        self.assertEqual(open(cal).read(), cal_text, 'calendar.json unchanged by saves and a restore')
        self.assertEqual(os.stat(cal).st_mtime_ns, before)
        self.assertFalse(any('calendar' in f for d in os.listdir(self.bk) for f in os.listdir(os.path.join(self.bk, d))), 'not in backups')
        self.assertEqual(self.call('GET', '/api/file/calendar.json')[0], 404, 'not a file the server serves')

    def test_schedule_off_when_no_folder(self):
        self.ed.hooks['schedule_dir'] = lambda: os.path.join(self.tmp, 'nope')
        self.assertFalse(self.call('GET', '/api/schedule')[1]['enabled'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
