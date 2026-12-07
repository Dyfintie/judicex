import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from judicex_memory_os.store import LegalMemoryStore
from judicex_memory_os.web_app import create_app
from judicex_memory_os.llm_provider import OpenAICompatibleClient


class ChatCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'chat.db'
        self.store = LegalMemoryStore(self.path)
        self.session = self.store.create_chat_session(title='Fictional invoice')['id']

    def tearDown(self):
        self.store.conn.close()
        self.tmp.cleanup()

    def test_idempotency_and_conflict(self):
        first = self.store.add_chat_message(self.session, 'user', 'Invoice', client_message_id='retry-1')
        second = self.store.add_chat_message(self.session, 'user', 'Invoice', client_message_id='retry-1')
        self.assertEqual(first['id'], second['id'])
        self.assertEqual(len(self.store.list_chat_messages(self.session)), 1)
        with self.assertRaises(ValueError):
            self.store.add_chat_message(self.session, 'user', 'Changed', client_message_id='retry-1')

    def test_session_retry_and_private_response_headers(self):
        first = self.store.create_chat_session(title='Retry creation', client_session_id='turn-123')
        second = self.store.create_chat_session(title='Retry creation', client_session_id='turn-123')
        self.assertEqual(first['id'], second['id'])
        client = create_app(db_path=self.path).test_client()
        response = client.get('/api/chat-sessions/' + first['id'])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(client.post('/api/chat-sessions', json={'client_session_id':'x'*129}).status_code, 400)
        self.assertEqual(client.post('/api/chat-sessions', json={'client_session_id': None}).status_code, 400)
        matter = self.store.create_matter(title='Fictional separate matter')
        self.assertEqual(client.post('/api/chat-sessions', json={
            'client_session_id': 'turn-123', 'matter_id': matter['id'],
        }).status_code, 409)

    def test_pagination_and_session_scope(self):
        ids = [self.store.add_chat_message(self.session, 'user', str(i))['id'] for i in range(125)]
        page = self.store.list_chat_messages_page(self.session)
        self.assertEqual([m['id'] for m in page['messages']], ids[-50:])
        older = self.store.list_chat_messages_page(self.session, before=page['next_cursor'])
        self.assertEqual([m['id'] for m in older['messages']], ids[25:75])
        other = self.store.create_chat_session(title='Other')['id']
        with self.assertRaises(ValueError):
            self.store.list_chat_messages_page(other, before=ids[0])
        client = create_app(db_path=self.path).test_client()
        response = client.get('/api/chat-sessions/' + self.session)
        self.assertEqual(len(response.json['session']['messages']), 50)
        self.assertEqual(client.get('/api/chat-sessions/' + self.session + '/messages?limit=bad').status_code, 400)

    def test_provider_routing_and_usage(self):
        messages = [{'role':'system','content':'Stable rules'}, {'role':'user','content':'Question'}]
        client = OpenAICompatibleClient(base_url='https://api.openai.com/v1', api_key='fictional', provider_label='OpenAI')
        payload, _ = client._chat_params('gpt-4.1', messages, 0, stream=True)
        self.assertEqual(payload['messages'], messages)
        self.assertTrue(payload['stream_options']['include_usage'])
        self.assertNotIn('fictional', payload['prompt_cache_key'])
        second, _ = client._chat_params('gpt-4.1', messages + [{'role':'user','content':'Next'}], 0, stream=False)
        self.assertEqual(payload['prompt_cache_key'], second['prompt_cache_key'])
        with patch('judicex_memory_os.llm_provider._post_json', return_value={'choices':[{'message':{'content':'Reply'}}], 'usage':{'prompt_tokens_details':{'cached_tokens':1024}}}):
            self.assertEqual(client.chat('gpt-4.1', messages), 'Reply')
            self.assertEqual(client.last_usage['prompt_tokens_details']['cached_tokens'], 1024)
        other = OpenAICompatibleClient(base_url='https://api.groq.com/openai/v1', api_key='fictional', provider_label='Groq')
        payload, _ = other._chat_params('model', messages, 0, stream=True)
        self.assertNotIn('prompt_cache_key', payload)
        self.assertNotIn('stream_options', payload)
