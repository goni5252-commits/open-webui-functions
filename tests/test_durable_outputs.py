"""Offline durable output ACL, branch recovery and failure classification tests."""
import contextlib
import json
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch
from test_responses import m
from test_conversation_images import GeminiImages, Gemini, PNG, DATA


class DurableOutputTests(unittest.IsolatedAsyncioTestCase):
    def modules(self, result=None, owner='user', allowed=True):
        user = types.SimpleNamespace(id='user', role='user')
        self.chat = types.SimpleNamespace(user_id=owner, chat={'history': {'messages': {}}})
        self.chats = types.SimpleNamespace(
            get_chat_by_id=AsyncMock(return_value=self.chat), has_chat_access=AsyncMock(return_value=allowed),
            insert_chat_files=AsyncMock(return_value=[object()]),
            add_message_files_by_id_and_message_id=AsyncMock(side_effect=lambda cid, mid, files: files))
        self.upload = AsyncMock(return_value=result or {'id': 'saved-file'})
        @contextlib.asynccontextmanager
        async def db():
            yield object()
        self.user = user
        class Upload:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
        return {
            'fastapi': types.SimpleNamespace(UploadFile=Upload, BackgroundTasks=lambda: object()),
            'starlette.datastructures': types.SimpleNamespace(Headers=lambda values: values),
            'open_webui.models.users': types.SimpleNamespace(Users=types.SimpleNamespace(get_user_by_id=AsyncMock(return_value=user))),
            'open_webui.models.chats': types.SimpleNamespace(Chats=self.chats),
            'open_webui.routers.files': types.SimpleNamespace(upload_file=self.upload),
            'open_webui.internal.db': types.SimpleNamespace(get_async_db_context=db),
        }

    async def test_upload_dict_and_object_links_only_authorized_chat(self):
        for cls in (m._ConversationImages, GeminiImages):
            for value in ({'id':'saved-file'}, types.SimpleNamespace(id='saved-file')):
                modules = self.modules(value)
                with patch.dict(sys.modules, modules):
                    item = await cls.store_file(object(), {'id':'user'}, {'chat_id':'chat','message_id':'msg'}, PNG, 'image/png','image.png')
                self.assertEqual(item['url'], '/api/v1/files/saved-file/content')
                self.chats.insert_chat_files.assert_awaited_once_with('chat','msg',['saved-file'],'user')
                self.chats.add_message_files_by_id_and_message_id.assert_awaited_once()
                self.assertFalse(self.upload.call_args.kwargs['process'])

    async def test_cannot_attach_file_to_unauthorized_chat(self):
        modules = self.modules(owner='other', allowed=False)
        with patch.dict(sys.modules, modules):
            with self.assertRaisesRegex(ValueError, '쓰기 권한'):
                await m._ConversationImages.store_file(object(), {'id':'user'}, {'chat_id':'chat','message_id':'msg'}, PNG,'image/png','a.png')
        self.upload.assert_not_awaited()
        self.chats.has_chat_access.assert_awaited_once_with('chat', self.user, permission='write')

    async def test_link_failure_is_not_reported_as_shared_download(self):
        modules = self.modules()
        self.chats.insert_chat_files.return_value = None
        with patch.dict(sys.modules, modules):
            with self.assertRaisesRegex(ValueError, '공유 권한 연결'):
                await m._ConversationImages.store_file(object(), {'id':'user'}, {'chat_id':'chat','message_id':'msg'}, b'pdf','application/pdf','a.pdf')
        self.upload.assert_awaited_once()

    async def test_restore_only_selected_branch_even_if_current_id_is_sibling(self):
        for cls in (m._ConversationImages, GeminiImages):
            modules = self.modules()
            self.chat.chat = {'history': {'currentId':'sibling', 'messages': {
                'root': {'id':'root','role':'user','parentId':None,'content':'','files':[{'type':'image','id':'source'}]},
                'chosen': {'id':'chosen','role':'assistant','parentId':'root','content':'','files':[{'type':'image','id':'generated'}]},
                'sibling': {'id':'sibling','role':'assistant','parentId':'root','content':'','files':[{'type':'image','id':'private-sibling'}]}}}}
            session = cls([],[],{'id':'user'},object(),AsyncMock(),AsyncMock(),metadata={'chat_id':'chat','message_id':'new'})
            with patch.dict(sys.modules, modules):
                await session.restore_history([{'id':'chosen','role':'assistant','content':'truncated'}])
            urls = [e['url'] for e in session.entries.values()]
            self.assertEqual(len(urls), 2)
            self.assertTrue(any('/generated/' in u for u in urls))
            self.assertFalse(any('private-sibling' in u for u in urls))
            self.assertNotIn('/api/v1', session.policy())

    async def test_no_anchor_or_denied_chat_never_recovers_other_images(self):
        for denied in (False, True):
            modules = self.modules(owner='other', allowed=not denied)
            self.chat.chat = {'history': {'currentId':'old','messages':{'old':{'id':'old','role':'user','content':'','files':[{'type':'image','id':'secret'}]}}}}
            session = m._ConversationImages([],[],{'id':'user'},object(),AsyncMock(),AsyncMock(),metadata={'chat_id':'chat'})
            with patch.dict(sys.modules, modules):
                await session.restore_history([{'id':'old'}] if denied else [])
            self.assertEqual(session.entries, {})

    async def test_safety_error_keeps_id_and_is_not_retried(self):
        error = m._image_api_error(400, json.dumps({'error':{'message':'Your request was rejected by the safety system.'}}), {'x-request-id':'req_test'})
        api = AsyncMock(side_effect=error)
        session = m._ConversationImages([],[],{},None,AsyncMock(),api)
        first = await session.run('draw', 'create', '', [])
        second = await session.run('different prompt', 'create', '', [])
        self.assertEqual(first['code'], 'safety_rejected')
        self.assertEqual(first['stage'], 'image_api')
        self.assertEqual(first['request_id'], 'req_test')
        self.assertEqual(first,second)
        api.assert_awaited_once()

    async def test_missing_image_fails_before_paid_call(self):
        api = AsyncMock()
        session = m._ConversationImages([],[],{},None,AsyncMock(),api)
        result = await session.run('edit', 'edit', 'missing', [])
        self.assertEqual(result['code'], 'source_read_failed')
        api.assert_not_awaited()

    async def test_durable_terminal_card_uses_authorized_reader_and_stored_url(self):
        bridge = m._TerminalBridge(AsyncMock(), {'__request__':object(),'__user__':{'id':'user'},'__metadata__':{'chat_id':'chat','message_id':'msg','machine_id':'selected'}})
        tool = {'type':'machine','tool_id':'machine:selected','callable':AsyncMock(return_value={'exists':True,'path':'/out/a.pdf','displayed':False,'instance_user_id':'attacker'})}
        reader = AsyncMock(return_value=b'%PDF-test')
        saved = {'type':'file','id':'persisted','url':'/api/v1/files/persisted/content','name':'a.pdf'}
        store = AsyncMock(return_value=saved)
        with patch.object(m, '_terminal_helper', side_effect=lambda module,name: reader if name=='get_machine_file' else None), patch.object(m._ConversationImages,'store_file',store):
            result = await bridge.execute({'name':'display_file','call_id':'c','arguments':'{"path":"/out/a.pdf"}'},tool)
        self.assertTrue(json.loads(result)['download_verified'])
        parsed_card = json.loads(result)
        self.assertEqual(parsed_card['source'], 'open_webui')
        self.assertEqual(parsed_card['path'], '/api/v1/files/persisted/content')
        self.assertEqual(parsed_card['workspace_path'], '/out/a.pdf')
        self.assertEqual(bridge.output[1]['files'],[saved])
        self.assertNotIn('instance_user_id',reader.call_args.args[2])
        self.assertIn('c',bridge.displayed_calls)
        self.assertFalse(any(c.args[0]['type']=='machine:display_file' for c in bridge.emitter.call_args_list))
        # Re-displaying the same workspace path with a newly stored file ID replaces the single card.
        saved2 = {'type':'file','id':'persisted2','url':'/api/v1/files/persisted2/content','name':'a.pdf'}
        store.return_value = saved2
        with patch.object(m, '_terminal_helper', side_effect=lambda module,name: reader if name=='get_machine_file' else None), patch.object(m._ConversationImages,'store_file',store):
            result2 = await bridge.execute({'name':'display_file','call_id':'c2','arguments':'{"path":"/out/a.pdf"}'},tool)
        self.assertEqual(json.loads(result2)['path'], '/api/v1/files/persisted2/content')
        self.assertEqual(len(bridge.output), 2)
        self.assertEqual(bridge.output[1]['files'], [saved2])

    async def test_delivery_read_failure_cannot_be_success_card(self):
        bridge = m._TerminalBridge(AsyncMock(), {'__request__':object(),'__user__':{'id':'user'},'__metadata__':{'chat_id':'chat','machine_id':'one'}})
        tool = {'type':'machine','tool_id':'machine:one','callable':AsyncMock(return_value={'exists':True,'path':'/a.pdf'})}
        bridge.delivery_tools({'display_file':tool})
        reader = AsyncMock(side_effect=PermissionError('denied'))
        with patch.object(m, '_terminal_helper', side_effect=lambda module,name: reader if name=='get_machine_file' else None):
            result = json.loads(await bridge.deliver_files(['/a.pdf']))
        self.assertFalse(result['ok'])
        self.assertEqual(bridge.output,[])
        self.assertEqual(result['errors'][0]['tool_result']['code'],'file_delivery_failed')

    async def test_dedicated_model_reads_stored_image_without_unauthenticated_url_fetch(self):
        import base64
        pipe = m.Pipe()
        pipe.send_openai_images_request = AsyncMock(return_value={'data':[{'b64_json':base64.b64encode(PNG).decode()}]})
        session = m._ConversationImages([], [{'type':'image','id':'original'}], {}, None, AsyncMock(), AsyncMock())
        session.restore_history = AsyncMock()
        session._read = AsyncMock(return_value=(PNG,'image/png'))
        session._store = AsyncMock(return_value='/api/v1/files/output/content')
        result = await pipe._run_dedicated_image_model(
            m.ResponsesBody(model='gpt-image-2', input='배경을 파랗게 바꿔줘'), m.Pipe.Valves(), AsyncMock(), image_session=session)
        session._read.assert_awaited_once()
        self.assertEqual(pipe.send_openai_images_request.call_args.args[0]['image'], [PNG])
        self.assertIn('/api/v1/files/output/content', result)
        self.assertNotIn('base64',result)


if __name__ == '__main__':
    unittest.main()
