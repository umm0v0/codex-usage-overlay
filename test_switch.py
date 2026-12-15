import unittest
import overlay as o


def session(sid, question):
    return dict(id=sid, sub=False, turns=[dict(q=question)])


def ui(title, text):
    return [['@title', title], [':你说：'], [':'+text]]


class Switching(unittest.TestCase):
    def setUp(self):
        self.sessions=[session('a','好'), session('b','好'), session('c','')]
        o.data={'thread_index':{'A':[('a',120)], 'B':[('b',125)], 'C':[('c',230)],
                               '旧会话':[('d',840)], '同名':[('a',120),('b',125)]}}

    def tearDown(self):
        o.data={}

    def test_switch_by_title_when_last_question_is_ambiguous(self):
        for title in ['A','B','A']:
            s,_=o.match(ui(title,'好'),self.sessions)
            self.assertEqual(s and s['id'],title.lower())

    def test_missing_question_still_has_session_total(self):
        s,pairs=o.match(ui('C','附件'),self.sessions)
        self.assertEqual(s and s['id'],'c')
        self.assertEqual(pairs,[])

    def test_missing_log_uses_only_index_total(self):
        s,pairs=o.match(ui('旧会话','好'),self.sessions)
        self.assertEqual(s and s.get('indexed_tokens'),840)
        self.assertEqual(pairs,[])

    def test_duplicate_title_never_guesses(self):
        self.assertEqual(o.match(ui('同名','好'),self.sessions),(None,[]))

    def test_unmatched_chat_keeps_history_access(self):
        nodes=ui('同名','好')
        s,pairs=o.display_session(nodes,self.sessions)
        self.assertTrue(s['unmatched'])
        self.assertFalse(s['turns'] or pairs)
        self.assertEqual(o.display_session([],self.sessions),(None,[]))

    def test_legacy_text_fallback(self):
        self.assertEqual(o.match([[':你说：'],[':好']],[self.sessions[0]])[0]['id'],'a')

    def test_repeated_turn_in_unique_session_does_not_get_wrong_badge(self):
        self.sessions[0]['turns']*=2
        s,pairs=o.match(ui('A','好'),self.sessions)
        self.assertEqual(s and s['id'],'a')
        self.assertFalse(pairs)
