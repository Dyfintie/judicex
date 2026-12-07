"""Additional client portal integration scenarios using only temporary data.

Run from the repository root with:
    python3 -m unittest discover -s tests -p test_client_portal_workflow_extended.py -v

The tests do not depend on the earlier regression-test additions. They exercise
actual HTTP routes through Flask's in-process test client. No listening server,
real legal documents, microphone, external APIs or language models are used.
"""

from __future__ import annotations

import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from judicex_memory_os.web_app import create_app


TEST_PASSWORD = 'fictional-extended-portal-password'
ALPHA_INVOICE = b'Invoice ALPHA-901\nAmount INR 25000\nPayment pending\n'
BETA_INVOICE = b'Invoice BETA-902\nAmount INR 70000\nPayment pending\n'


class PortalWorkflowExtendedTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='judicex-extended-portal-')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / 'workflow.db'
        env = patch.dict('os.environ', {
            'JUDICEX_INTAKE_DEMO': '1',
            'JUDICEX_LOCAL_PASSWORD': TEST_PASSWORD,
            'JUDICEX_LOCAL_PASSWORD_HASH': '',
        })
        env.start()
        self.addCleanup(env.stop)
        self.app = self.new_app()
        self.lawyer = self.authenticate(self.app)
        self.alpha = self.open_client(self.app, 'Fictional Alpha matter')
        self.beta = self.open_client(self.app, 'Fictional Beta matter')

    def new_app(self):
        app = create_app(db_path=self.db)
        app.config.update(TESTING=True)
        return app

    def authenticate(self, app):
        lawyer = app.test_client()
        self.ok(lawyer.post('/api/auth/login', json={'password': TEST_PASSWORD}))
        return lawyer

    def ok(self, response):
        self.assertGreaterEqual(response.status_code, 200)
        self.assertLess(response.status_code, 300, response.get_data(as_text=True)[:500])
        return response

    def open_client(self, app, title, *, matter_id=None):
        if matter_id is None:
            matter = self.ok(self.lawyer.post('/api/matters', json={'title': title}))
            matter_id = matter.json['matter']['id']
        invite = self.ok(self.lawyer.post('/api/intake/rooms', json={'matter_id': matter_id})).json
        return {
            'matter': matter_id,
            'id': invite['id'],
            'token': invite['invite'],
            'browser': app.test_client(),
        }

    @staticmethod
    def headers(client):
        return {'Authorization': 'Bearer ' + client['token']}

    @staticmethod
    def client_path(client):
        return '/api/intake/client/' + client['id']

    @staticmethod
    def lawyer_path(client):
        return '/api/intake/rooms/' + client['id']

    def upload(self, client, name, content, *, headers=None):
        return client['browser'].post(
            self.client_path(client),
            headers=self.headers(client) if headers is None else headers,
            data={'action': 'upload', 'file': (io.BytesIO(content), name)},
            content_type='multipart/form-data',
        )

    def share(self, client, text, *, consent=True, turn_id=None):
        return client['browser'].post(
            self.client_path(client), headers=self.headers(client),
            json={'action': 'turn', 'text': text, 'consent': consent,
                  'id': turn_id or str(uuid4())},
        )

    def state(self, client):
        return self.ok(client['browser'].get(
            self.client_path(client), headers=self.headers(client),
        )).json

    def review(self, client):
        return self.ok(self.lawyer.get(self.lawyer_path(client))).json

    def documents(self, client, *, lawyer=None):
        lawyer = self.lawyer if lawyer is None else lawyer
        return self.ok(lawyer.get('/api/matters/' + client['matter'] + '/documents')).json['documents']

    def detail(self, doc_id, *, lawyer=None):
        lawyer = self.lawyer if lawyer is None else lawyer
        return self.ok(lawyer.get('/api/matter-documents/' + doc_id)).json['document']

    def binary(self, doc_id, *, lawyer=None):
        lawyer = self.lawyer if lawyer is None else lawyer
        response = self.ok(lawyer.get('/api/matter-documents/' + doc_id + '/file'))
        try:
            return response.data
        finally:
            response.close()

    def end(self, client):
        return self.ok(self.lawyer.post(self.lawyer_path(client), json={'action': 'end'}))

    def assert_document(self, client, content, filename, *, lawyer=None):
        docs = self.documents(client, lawyer=lawyer)
        self.assertEqual(len(docs), 1)
        detail = self.detail(docs[0]['id'], lawyer=lawyer)
        self.assertEqual(detail['matter_id'], client['matter'])
        metadata = detail['metadata']
        self.assertEqual(metadata['uploaded_filename'], filename)
        self.assertEqual(metadata['intake_room'], client['id'])
        self.assertEqual(metadata['binary_sha256'], hashlib.sha256(content).hexdigest())
        self.assertEqual(self.binary(detail['id'], lawyer=lawyer), content)
        stored = Path(metadata['stored_path']).resolve()
        self.assertTrue(stored.is_relative_to(self.root.resolve()))
        self.assertEqual(stored.read_bytes(), content)
        return detail

    def test_interleaved_client_workflows_do_not_mix_documents_or_statements(self):
        self.ok(self.share(self.alpha, 'My name is Asha Rao.'))
        self.ok(self.upload(self.beta, 'beta.txt', BETA_INVOICE))
        self.ok(self.share(self.beta, 'My name is Dev Kumar.'))
        self.ok(self.upload(self.alpha, 'alpha.txt', ALPHA_INVOICE))
        self.assertEqual(self.state(self.alpha)['files'], ['alpha.txt'])
        self.assertEqual(self.state(self.beta)['files'], ['beta.txt'])
        self.assertEqual(self.review(self.alpha)['form']['client']['value'], 'Asha Rao')
        self.assertEqual(self.review(self.beta)['form']['client']['value'], 'Dev Kumar')
        self.assert_document(self.alpha, ALPHA_INVOICE, 'alpha.txt')
        self.assert_document(self.beta, BETA_INVOICE, 'beta.txt')

    def test_same_filename_in_distinct_matters_keeps_original_binary(self):
        self.ok(self.upload(self.alpha, 'invoice.txt', ALPHA_INVOICE))
        self.ok(self.upload(self.beta, 'invoice.txt', BETA_INVOICE))
        first = self.assert_document(self.alpha, ALPHA_INVOICE, 'invoice.txt')
        second = self.assert_document(self.beta, BETA_INVOICE, 'invoice.txt')
        self.assertNotEqual(first['id'], second['id'])
        self.assertNotEqual(first['metadata']['stored_path'], second['metadata']['stored_path'])

    def test_identical_bytes_in_distinct_matters_remain_separate(self):
        for client in (self.alpha, self.beta):
            self.ok(self.upload(client, 'invoice.txt', ALPHA_INVOICE))
        first = self.assert_document(self.alpha, ALPHA_INVOICE, 'invoice.txt')
        second = self.assert_document(self.beta, ALPHA_INVOICE, 'invoice.txt')
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(first['metadata']['binary_sha256'], second['metadata']['binary_sha256'])
        self.assertNotEqual(first['metadata']['stored_path'], second['metadata']['stored_path'])

    def test_multiple_invitations_for_same_matter_keep_room_state_separate(self):
        third = self.open_client(self.app, '', matter_id=self.alpha['matter'])
        self.ok(self.upload(self.alpha, 'invoice.txt', ALPHA_INVOICE))
        self.ok(self.share(third, 'My name is Dev Kumar.'))
        self.assertEqual(self.state(self.alpha)['files'], ['invoice.txt'])
        self.assertEqual(self.state(third)['files'], [])
        self.assertEqual(self.review(self.alpha)['turns'], [])
        self.assertEqual(len(self.review(third)['turns']), 1)
        self.assertEqual(len(self.documents(third)), 1)

    def test_same_turn_id_is_independent_across_client_rooms(self):
        identifier = str(uuid4())
        self.ok(self.share(self.alpha, 'Alpha statement', turn_id=identifier))
        self.ok(self.share(self.beta, 'Beta statement', turn_id=identifier))
        self.assertEqual(self.review(self.alpha)['turns'][0]['text'], 'Alpha statement')
        self.assertEqual(self.review(self.beta)['turns'][0]['text'], 'Beta statement')

    def test_retried_turn_with_changed_text_preserves_original_statement(self):
        identifier = str(uuid4())
        self.ok(self.share(self.alpha, 'Original statement', turn_id=identifier))
        self.ok(self.share(self.alpha, 'Unexpected replacement', turn_id=identifier))
        self.assertEqual(self.review(self.alpha)['turns'], [
            {'id': identifier, 'text': 'Original statement'},
        ])

    def test_failed_cross_room_upload_does_not_affect_either_room(self):
        result = self.upload(self.beta, 'wrong-room.txt', ALPHA_INVOICE,
                             headers=self.headers(self.alpha))
        self.assertEqual(result.status_code, 404)
        for client in (self.alpha, self.beta):
            self.assertEqual(self.state(client)['files'], [])
            self.assertEqual(self.documents(client), [])
        self.ok(self.upload(self.beta, 'correct-room.txt', BETA_INVOICE))
        self.assert_document(self.beta, BETA_INVOICE, 'correct-room.txt')

    def test_rejected_statement_does_not_remove_an_uploaded_invoice(self):
        self.ok(self.upload(self.alpha, 'invoice.txt', ALPHA_INVOICE))
        rejected = self.share(self.alpha, 'Unconsented words', consent=False)
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(self.review(self.alpha)['turns'], [])
        self.assert_document(self.alpha, ALPHA_INVOICE, 'invoice.txt')

    def test_rejected_upload_does_not_remove_accepted_statement(self):
        self.ok(self.share(self.alpha, 'My name is Asha Rao.'))
        self.assertEqual(self.upload(self.alpha, 'unsupported.exe', b'fiction').status_code, 400)
        self.assertEqual(self.review(self.alpha)['form']['client']['value'], 'Asha Rao')
        self.assertEqual(self.documents(self.alpha), [])

    def test_ending_one_room_leaves_other_client_room_usable(self):
        self.end(self.alpha)
        self.assertTrue(self.state(self.alpha)['ended'])
        self.assertFalse(self.state(self.beta)['ended'])
        self.assertEqual(self.upload(self.alpha, 'closed.txt', ALPHA_INVOICE).status_code, 409)
        self.ok(self.upload(self.beta, 'open.txt', BETA_INVOICE))
        self.assert_document(self.beta, BETA_INVOICE, 'open.txt')

    def test_client_initiated_end_blocks_new_upload_but_retains_old_invoice(self):
        self.ok(self.upload(self.alpha, 'invoice.txt', ALPHA_INVOICE))
        self.ok(self.alpha['browser'].post(self.client_path(self.alpha),
                headers=self.headers(self.alpha), json={'action': 'end'}))
        self.assertTrue(self.review(self.alpha)['ended'])
        self.assertEqual(self.upload(self.alpha, 'late.txt', BETA_INVOICE).status_code, 409)
        self.assert_document(self.alpha, ALPHA_INVOICE, 'invoice.txt')

    def test_new_lawyer_session_can_retrieve_already_uploaded_invoice(self):
        self.ok(self.upload(self.alpha, 'invoice.txt', ALPHA_INVOICE))
        independent_lawyer = self.authenticate(self.app)
        self.assert_document(self.alpha, ALPHA_INVOICE, 'invoice.txt', lawyer=independent_lawyer)

    def test_invoice_survives_application_recreation_even_when_invitation_does_not(self):
        self.ok(self.upload(self.alpha, 'invoice.txt', ALPHA_INVOICE))
        restarted_app = self.new_app()
        new_lawyer = self.authenticate(restarted_app)
        new_guest = restarted_app.test_client()
        response = new_guest.get(self.client_path(self.alpha), headers=self.headers(self.alpha))
        self.assertEqual(response.status_code, 404)
        self.assert_document(self.alpha, ALPHA_INVOICE, 'invoice.txt', lawyer=new_lawyer)

    def test_document_does_not_become_public_when_room_ends(self):
        self.ok(self.upload(self.alpha, 'invoice.txt', ALPHA_INVOICE))
        doc_id = self.documents(self.alpha)[0]['id']
        self.end(self.alpha)
        for suffix in ('', '/file', '/download', '/preview'):
            with self.subTest(suffix=suffix):
                result = self.alpha['browser'].get('/api/matter-documents/' + doc_id + suffix,
                                                   headers=self.headers(self.alpha))
                self.assertEqual(result.status_code, 401)

    def test_expiry_boundary_does_not_delete_delivered_invoice(self):
        # A fresh app avoids interaction with earlier real-time invitations.
        self.app = self.new_app()
        self.lawyer = self.authenticate(self.app)
        with patch('judicex_memory_os.intake.monotonic', return_value=100.0):
            client = self.open_client(self.app, 'Expiry test')
            self.ok(self.upload(client, 'invoice.txt', ALPHA_INVOICE))
        with patch('judicex_memory_os.intake.monotonic', return_value=7299.9):
            self.assertEqual(self.state(client)['files'], ['invoice.txt'])
        with patch('judicex_memory_os.intake.monotonic', return_value=7300.0):
            self.assertEqual(client['browser'].get(self.client_path(client),
                             headers=self.headers(client)).status_code, 404)
            self.assertEqual(self.upload(client, 'expired.txt', BETA_INVOICE).status_code, 404)
        self.assert_document(client, ALPHA_INVOICE, 'invoice.txt')

    def test_expired_invitation_cannot_be_used_after_new_room_is_created(self):
        self.app = self.new_app()
        self.lawyer = self.authenticate(self.app)
        with patch('judicex_memory_os.intake.monotonic', return_value=100.0):
            old = self.open_client(self.app, 'Old invitation')
        with patch('judicex_memory_os.intake.monotonic', return_value=7301.0):
            fresh = self.open_client(self.app, '', matter_id=old['matter'])
            result = old['browser'].get(self.client_path(fresh), headers=self.headers(old))
            self.assertEqual(result.status_code, 404)
            self.ok(self.upload(fresh, 'fresh.txt', ALPHA_INVOICE))
            self.assert_document(fresh, ALPHA_INVOICE, 'fresh.txt')

    def test_multiple_distinct_invoice_uploads_keep_their_bytes(self):
        examples = {
            'invoice-original.txt': ALPHA_INVOICE,
            'invoice-revision.txt': BETA_INVOICE,
            'payment-reminder.txt': b'Fictional reminder: invoice remains unpaid.',
        }
        for name, content in examples.items():
            self.ok(self.upload(self.alpha, name, content))
        self.assertEqual(self.state(self.alpha)['files'], list(examples))
        docs = self.documents(self.alpha)
        self.assertEqual(len(docs), len(examples))
        observed = {}
        for doc in docs:
            detail = self.detail(doc['id'])
            observed[detail['metadata']['uploaded_filename']] = self.binary(doc['id'])
        self.assertEqual(observed, examples)

    def test_different_content_with_same_filename_in_same_room_is_not_overwritten(self):
        for content in (ALPHA_INVOICE, BETA_INVOICE):
            self.ok(self.upload(self.alpha, 'invoice.txt', content))
        docs = self.documents(self.alpha)
        self.assertEqual(len(docs), 2)
        self.assertEqual({self.binary(doc['id']) for doc in docs}, {ALPHA_INVOICE, BETA_INVOICE})
        self.assertEqual(self.state(self.alpha)['files'], ['invoice.txt', 'invoice.txt'])

    def test_transcript_limit_is_per_room_not_per_application(self):
        for index in range(80):
            self.ok(self.share(self.alpha, f'Fictional statement {index}'))
        self.assertEqual(self.share(self.alpha, 'Overflow statement').status_code, 409)
        self.ok(self.share(self.beta, 'Separate client statement'))
        self.assertEqual(len(self.review(self.alpha)['turns']), 80)
        self.assertEqual(len(self.review(self.beta)['turns']), 1)

    def test_room_upload_limit_is_independent_for_each_client(self):
        for index in range(10):
            self.ok(self.upload(self.alpha, f'alpha-{index}.txt', f'Invoice {index}'.encode()))
        self.assertEqual(self.upload(self.alpha, 'extra.txt', ALPHA_INVOICE).status_code, 409)
        self.ok(self.upload(self.beta, 'beta.txt', BETA_INVOICE))
        self.assertEqual(len(self.state(self.alpha)['files']), 10)
        self.assert_document(self.beta, BETA_INVOICE, 'beta.txt')

    def test_client_portal_template_sets_private_referrer_policy(self):
        page = self.ok(self.alpha['browser'].get('/intake/client')).get_data(as_text=True)
        self.assertIn('name="referrer" content="no-referrer"', page)
        self.assertIn('data-role="client"', page)
        self.assertNotIn(self.alpha['token'], page)
        self.assertNotIn(self.beta['token'], page)

    def test_client_state_never_contains_other_room_or_review_data(self):
        self.ok(self.share(self.alpha, 'My name is Asha Rao.'))
        self.ok(self.upload(self.beta, 'beta-private.txt', BETA_INVOICE))
        state = self.state(self.alpha)
        for private_key in ('turns', 'uploads', 'form', 'saved', 'invite', 'matter_id', 'matter', 'copilot', 'whatsapp_status'):
            self.assertNotIn(private_key, state)
        self.assertTrue({'files', 'offer', 'answer', 'ended'}.issubset(state))
        self.assertEqual(state['files'], [])
        self.assertNotIn('beta-private.txt', str(state))
        self.assertNotIn('Asha Rao', str(state))

    def test_invalid_json_action_cannot_change_existing_uploads(self):
        self.ok(self.upload(self.alpha, 'invoice.txt', ALPHA_INVOICE))
        for value in ([], 'invalid', 42):
            with self.subTest(value=value):
                response = self.alpha['browser'].post(
                    self.client_path(self.alpha), headers=self.headers(self.alpha), json=value,
                )
                self.assertEqual(response.status_code, 400)
        self.assert_document(self.alpha, ALPHA_INVOICE, 'invoice.txt')

    def test_unknown_client_action_does_not_mutate_any_room_state(self):
        before = self.state(self.alpha)
        response = self.alpha['browser'].post(
            self.client_path(self.alpha), headers=self.headers(self.alpha),
            json={'action': 'replace_invoice', 'matter_id': self.beta['matter']},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.state(self.alpha), before)
        self.assertEqual(self.documents(self.alpha), [])
        self.assertEqual(self.documents(self.beta), [])

    def test_client_cannot_redirect_an_upload_by_supplying_another_matter_id(self):
        response = self.alpha['browser'].post(
            self.client_path(self.alpha), headers=self.headers(self.alpha),
            data={'action': 'upload', 'matter_id': self.beta['matter'],
                  'file': (io.BytesIO(ALPHA_INVOICE), 'invoice.txt')},
            content_type='multipart/form-data',
        )
        self.ok(response)
        self.assert_document(self.alpha, ALPHA_INVOICE, 'invoice.txt')
        self.assertEqual(self.documents(self.beta), [])

    def test_a_second_guest_browser_with_valid_link_sees_uploaded_file_list(self):
        self.ok(self.upload(self.alpha, 'invoice.txt', ALPHA_INVOICE))
        fresh_browser = self.app.test_client()
        response = self.ok(fresh_browser.get(self.client_path(self.alpha),
                                            headers=self.headers(self.alpha)))
        self.assertEqual(response.json['files'], ['invoice.txt'])
        self.assertNotIn('turns', response.json)
        self.assertNotIn('matter_id', response.json)
        missing = fresh_browser.get(self.client_path(self.alpha))
        self.assertEqual(missing.status_code, 404)

    def test_valid_token_does_not_authorize_a_lawyer_document_update(self):
        self.ok(self.upload(self.alpha, 'invoice.txt', ALPHA_INVOICE))
        doc_id = self.documents(self.alpha)[0]['id']
        response = self.alpha['browser'].patch(
            '/api/matter-documents/' + doc_id, headers=self.headers(self.alpha),
            json={'title': 'Unauthorized replacement', 'content': 'Unapproved changes'},
        )
        self.assertEqual(response.status_code, 401)
        self.assert_document(self.alpha, ALPHA_INVOICE, 'invoice.txt')


if __name__ == '__main__':
    unittest.main()
